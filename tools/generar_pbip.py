"""Genera el proyecto de Power BI (formato PBIP: modelo TMDL + informe PBIR) en powerbi/.

    python tools/generar_pbip.py

El modelo lee los CSV directamente de GitHub (raw.githubusercontent.com), así que el
informe publicado en Power BI Service puede refrescarse solo, sin gateway.
Si editas el informe en Power BI Desktop y guardas, no vuelvas a ejecutar este script
o perderás esos cambios (sobrescribe powerbi/ entero).
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
NAME = "Mercaproper"
REPO_PATH = "Propergolz/mercaproper/main/data/"
NS = uuid.UUID("6f1c2b1e-8f0a-4e7e-9d2a-6d6b1b7a3c11")


def tag(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def q(name: str) -> str:
    """Nombre TMDL, entre comillas si hace falta."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        return name
    return "'" + name.replace("'", "''") + "'"


def indent(text: str, tabs: int) -> str:
    pad = "\t" * tabs
    return "\n".join(pad + line if line.strip() else "" for line in text.strip("\n").splitlines())


# ---------------------------------------------------------------------------
# Modelo semántico
# ---------------------------------------------------------------------------

# (nombre, tipo TMDL, formato, opciones)
S, I, D, DT, B = "string", "int64", "double", "dateTime", "boolean"

M_PRODUCTOS = """
let
    Origen = LeerCsv("productos.csv", {
        {"marca_propia", type logical}, {"peso_variable", type logical}, {"activo", type logical},
        {"primera_fecha", type date}, {"ultima_fecha", type date},
        {"precio_actual", type number}, {"precio_referencia_actual", type number}}),
    Marca = Table.ReplaceValue(Origen, null, "(sin marca)", Replacer.ReplaceValue, {"marca"}),
    TipoMarca = Table.AddColumn(Marca, "Tipo de marca",
        each if [marca_propia] = true then "Marca propia" else "Otras marcas", type text),
    Terminacion = Table.AddColumn(TipoMarca, "Terminación precio",
        each if [precio_actual] = null then null
             else Number.Mod(Number.Round([precio_actual] * 100), 10), Int64.Type),
    Resultado = Table.SelectColumns(Terminacion, {"id_producto", "producto", "marca", "Tipo de marca",
        "peso_variable", "formato_envase", "unidad_venta", "categoria", "subcategoria",
        "primera_fecha", "ultima_fecha", "activo", "precio_actual", "precio_referencia_actual",
        "Terminación precio"})
in
    Resultado
"""

M_PRECIOS_DIARIOS = """
let
    Tramos = LeerCsv("precios.csv", {
        {"fecha_desde", type date}, {"fecha_hasta", type date}, {"precio", type number},
        {"precio_referencia", type number}, {"cantidad_unidad", type number}}),
    Variables = List.Buffer(
        Table.SelectRows(
            LeerCsv("productos.csv", {{"peso_variable", type logical}}),
            each [peso_variable] = true)[id_producto]),
    Comparable = Table.AddColumn(Tramos, "precio_comparable",
        each if List.Contains(Variables, [id_producto]) then [precio_referencia] else [precio],
        type number),
    Fechas = Table.AddColumn(Comparable, "fecha",
        each List.Dates([fecha_desde], Duration.Days([fecha_hasta] - [fecha_desde]) + 1,
            #duration(1, 0, 0, 0))),
    Expandido = Table.ExpandListColumn(Fechas, "fecha"),
    Tipado = Table.TransformColumnTypes(Expandido, {{"fecha", type date}}),
    Resultado = Table.SelectColumns(Tipado, {"id_producto", "fecha", "precio",
        "precio_referencia", "precio_comparable", "cantidad_unidad"})
in
    Resultado
"""

M_CAMBIOS = """
let
    Origen = LeerCsv("cambios.csv", {
        {"fecha", type date}, {"peso_variable", type logical},
        {"precio_anterior", type number}, {"precio_nuevo", type number},
        {"diferencia", type number}, {"variacion_pct", type number},
        {"precio_referencia_anterior", type number}, {"precio_referencia_nuevo", type number},
        {"variacion_referencia_pct", type number}, {"cantidad_anterior", type number},
        {"cantidad_nueva", type number}, {"cambio_cantidad", type logical},
        {"reduflacion", type logical}, {"dias_precio_anterior", Int64.Type},
        {"tras_ausencia", type logical}}),
    Orden = Table.AddColumn(Origen, "Orden tramo", each
        let v = [variacion_pct] in
        if v = null or v = 0 then null
        else if v < -0.2 then 1 else if v < -0.1 then 2 else if v < -0.05 then 3
        else if v < 0 then 4 else if v <= 0.05 then 5 else if v <= 0.1 then 6
        else if v <= 0.2 then 7 else 8, Int64.Type),
    Tramo = Table.AddColumn(Orden, "Tramo variación", each
        if [Orden tramo] = null then null else
        {"< -20 %", "-20 a -10 %", "-10 a -5 %", "-5 a 0 %", "0 a 5 %", "5 a 10 %",
         "10 a 20 %", "> 20 %"}{[Orden tramo] - 1}, type text),
    Resultado = Table.SelectColumns(Tramo, {"id_producto", "fecha", "peso_variable",
        "precio_anterior", "precio_nuevo", "diferencia", "variacion_pct",
        "precio_referencia_anterior", "precio_referencia_nuevo", "variacion_referencia_pct",
        "cantidad_anterior", "cantidad_nueva", "formato_cantidad", "tipo", "cambio_cantidad",
        "reduflacion", "dias_precio_anterior", "tras_ausencia", "resultado_bajada",
        "Tramo variación", "Orden tramo"})
in
    Resultado
"""

M_CATALOGO = """
let
    Origen = LeerCsv("catalogo.csv", {
        {"periodo", Int64.Type}, {"fecha_alta", type date}, {"ultima_fecha", type date},
        {"fecha_baja", type date}, {"alta_inicial", type logical},
        {"dias_en_catalogo", Int64.Type}})
in
    Origen
"""

M_CAPTURAS = """
let
    Origen = LeerCsv("capturas.csv", {{"fecha", type date}, {"productos", Int64.Type}})
in
    Origen
"""

M_IPC = """
let
    Origen = LeerCsv("ipc.csv", {{"fecha", type date}, {"indice", type number}})
in
    Origen
"""

M_CESTA = """
let
    Origen = LeerCsv("cesta.csv", {{"unidades", type number}})
in
    Origen
"""

M_CALENDARIO = """
let
    TablaCapturas = LeerCsv("capturas.csv", {{"fecha", type date}}),
    Inicio = List.Min(TablaCapturas[fecha]),
    Fin = List.Max(TablaCapturas[fecha]),
    Lista = List.Dates(Inicio, Duration.Days(Fin - Inicio) + 1, #duration(1, 0, 0, 0)),
    Tabla = Table.FromList(Lista, Splitter.SplitByNothing(), {"Fecha"}),
    Tipado = Table.TransformColumnTypes(Tabla, {{"Fecha", type date}}),
    Anio = Table.AddColumn(Tipado, "Año", each Date.Year([Fecha]), Int64.Type),
    Mes = Table.AddColumn(Anio, "Mes", each Text.From(Date.Year([Fecha])) & "-"
        & Text.PadStart(Text.From(Date.Month([Fecha])), 2, "0"), type text),
    InicioMes = Table.AddColumn(Mes, "Inicio de mes", each Date.StartOfMonth([Fecha]), type date),
    DiaNum = Table.AddColumn(InicioMes, "Día semana num",
        each Date.DayOfWeek([Fecha], Day.Monday) + 1, Int64.Type),
    Dia = Table.AddColumn(DiaNum, "Día semana", each
        {"lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"}
        {Date.DayOfWeek([Fecha], Day.Monday)}, type text)
in
    Dia
"""

M_LEER_CSV = f"""
(archivo as text, tipos as list) as table =>
let
    Origen = Csv.Document(
        Web.Contents("https://raw.githubusercontent.com",
            [RelativePath = "{REPO_PATH}" & archivo]),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Cabeceras = Table.PromoteHeaders(Origen, [PromoteAllScalars = true]),
    SinVacios = Table.ReplaceValue(Cabeceras, "", null, Replacer.ReplaceValue,
        Table.ColumnNames(Cabeceras)),
    Tipado = Table.TransformColumnTypes(SinVacios, tipos, "en-US")
in
    Tipado
"""

PCT = "0.0%;-0.0%;0.0%"
EUR = "#,0.00 €;-#,0.00 €;#,0.00 €"
DATE = "dd/mm/yyyy"

TABLES = {
    "Productos": (M_PRODUCTOS, [
        ("id_producto", S, None, {}), ("producto", S, None, {}), ("marca", S, None, {}),
        ("Tipo de marca", S, None, {}), ("peso_variable", B, None, {}),
        ("formato_envase", S, None, {}), ("unidad_venta", S, None, {}),
        ("categoria", S, None, {}), ("subcategoria", S, None, {}),
        ("primera_fecha", DT, DATE, {}), ("ultima_fecha", DT, DATE, {}),
        ("activo", B, None, {}), ("precio_actual", D, EUR, {}),
        ("precio_referencia_actual", D, EUR, {}), ("Terminación precio", I, "0", {}),
    ]),
    "PreciosDiarios": (M_PRECIOS_DIARIOS, [
        ("id_producto", S, None, {}), ("fecha", DT, DATE, {}), ("precio", D, EUR, {}),
        ("precio_referencia", D, EUR, {}), ("precio_comparable", D, EUR, {}),
        ("cantidad_unidad", D, "0.###", {}),
    ]),
    "Cambios": (M_CAMBIOS, [
        ("id_producto", S, None, {}), ("fecha", DT, DATE, {}), ("peso_variable", B, None, {}),
        ("precio_anterior", D, EUR, {}), ("precio_nuevo", D, EUR, {}),
        ("diferencia", D, EUR, {}), ("variacion_pct", D, PCT, {}),
        ("precio_referencia_anterior", D, EUR, {}), ("precio_referencia_nuevo", D, EUR, {}),
        ("variacion_referencia_pct", D, PCT, {}), ("cantidad_anterior", D, "0.###", {}),
        ("cantidad_nueva", D, "0.###", {}), ("formato_cantidad", S, None, {}),
        ("tipo", S, None, {}), ("cambio_cantidad", B, None, {}), ("reduflacion", B, None, {}),
        ("dias_precio_anterior", I, "0", {}), ("tras_ausencia", B, None, {}),
        ("resultado_bajada", S, None, {}),
        ("Tramo variación", S, None, {"sortBy": "Orden tramo"}),
        ("Orden tramo", I, "0", {"hidden": True}),
    ]),
    "Catalogo": (M_CATALOGO, [
        ("id_producto", S, None, {}), ("periodo", I, "0", {}), ("fecha_alta", DT, DATE, {}),
        ("ultima_fecha", DT, DATE, {}), ("fecha_baja", DT, DATE, {}),
        ("alta_inicial", B, None, {}), ("dias_en_catalogo", I, "0", {}),
    ]),
    "Capturas": (M_CAPTURAS, [("fecha", DT, DATE, {}), ("productos", I, "0", {})]),
    "IPC": (M_IPC, [
        ("fecha", DT, DATE, {}), ("ambito", S, None, {}), ("serie", S, None, {}),
        ("indice", D, "0.000", {}),
    ]),
    "Cesta": (M_CESTA, [
        ("id_producto", S, None, {}), ("unidades", D, "0.##", {}), ("descripcion", S, None, {}),
    ]),
    "Calendario": (M_CALENDARIO, [
        ("Fecha", DT, DATE, {}), ("Año", I, "0", {}), ("Mes", S, None, {}),
        ("Inicio de mes", DT, DATE, {}), ("Día semana num", I, "0", {"hidden": True}),
        ("Día semana", S, None, {"sortBy": "Día semana num"}),
    ]),
}

NO_CAMBIO = 'Cambios[tipo] <> "sin cambio de precio"'


def index_measure(column: str) -> str:
    return f"""
VAR FechaBase = [Fecha base]
VAR FechaFinal = [Fecha final]
VAR Pares =
    ADDCOLUMNS (
        CALCULATETABLE ( VALUES ( PreciosDiarios[id_producto] ), PreciosDiarios[fecha] = FechaFinal ),
        "@inicial", CALCULATE ( MAX ( PreciosDiarios[{column}] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = FechaBase ),
        "@final", CALCULATE ( MAX ( PreciosDiarios[{column}] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = FechaFinal )
    )
VAR Validos = FILTER ( Pares, [@inicial] > 0 && [@final] > 0 )
RETURN
    IF ( COUNTROWS ( Validos ) > 0, 100 * GEOMEANX ( Validos, [@final] / [@inicial] ) )
"""


def ipc_measure(ambito: str) -> str:
    return f"""
VAR FechaBase = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )
VAR MesBase = DATE ( YEAR ( FechaBase ), MONTH ( FechaBase ), 1 )
VAR MesActual = MAX ( Calendario[Inicio de mes] )
VAR Base = CALCULATE ( MAX ( IPC[indice] ), IPC[ambito] = "{ambito}", IPC[fecha] = MesBase )
VAR Actual = CALCULATE ( MAX ( IPC[indice] ), IPC[ambito] = "{ambito}", IPC[fecha] = MesActual )
RETURN
    IF ( NOT ISBLANK ( Actual ) && NOT ISBLANK ( Base ), 100 * Actual / Base )
"""


CESTA_FINAL = """
VAR FechaFinal = CALCULATE ( MAX ( PreciosDiarios[fecha] ), REMOVEFILTERS ( Productos ) )
RETURN
    SUMX (
        Cesta,
        VAR Id = Cesta[id_producto]
        VAR Precio =
            CALCULATE (
                LASTNONBLANKVALUE ( PreciosDiarios[fecha], MAX ( PreciosDiarios[precio] ) ),
                REMOVEFILTERS ( Calendario ), REMOVEFILTERS ( Productos ),
                PreciosDiarios[id_producto] = Id, PreciosDiarios[fecha] <= FechaFinal
            )
        RETURN Cesta[unidades] * Precio
    )
"""

CESTA_INICIAL = """
VAR FechaBase = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ), REMOVEFILTERS ( Productos ) )
RETURN
    SUMX (
        Cesta,
        VAR Id = Cesta[id_producto]
        VAR Precio =
            CALCULATE (
                FIRSTNONBLANKVALUE ( PreciosDiarios[fecha], MAX ( PreciosDiarios[precio] ) ),
                REMOVEFILTERS ( Calendario ), REMOVEFILTERS ( Productos ),
                PreciosDiarios[id_producto] = Id, PreciosDiarios[fecha] >= FechaBase
            )
        RETURN Cesta[unidades] * Precio
    )
"""

# (nombre, DAX, formato, carpeta)
MEASURES = [
    ("Fecha base", "CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )", DATE, "Fechas"),
    ("Fecha final", "MAX ( PreciosDiarios[fecha] )", DATE, "Fechas"),
    ("Índice de precios", index_measure("precio_comparable"), "0.0", "Índices"),
    ("Índice precio por kg-l", index_measure("precio_referencia"), "0.0", "Índices"),
    ("Variación índice %", "VAR I = [Índice de precios] RETURN IF ( NOT ISBLANK ( I ), I / 100 - 1 )", PCT, "Índices"),
    ("Variación precio por kg-l %", "VAR I = [Índice precio por kg-l] RETURN IF ( NOT ISBLANK ( I ), I / 100 - 1 )", PCT, "Índices"),
    ("Precio inicial", """
VAR F = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )
RETURN CALCULATE ( AVERAGE ( PreciosDiarios[precio] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = F )
""", EUR, "Productos"),
    ("Precio final", """
VAR F = MAX ( PreciosDiarios[fecha] )
RETURN CALCULATE ( AVERAGE ( PreciosDiarios[precio] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = F )
""", EUR, "Productos"),
    ("Variación producto %", """
VAR FI = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )
VAR FF = MAX ( PreciosDiarios[fecha] )
VAR PrecioIni = CALCULATE ( AVERAGE ( PreciosDiarios[precio_comparable] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = FI )
VAR PrecioFin = CALCULATE ( AVERAGE ( PreciosDiarios[precio_comparable] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = FF )
RETURN IF ( PrecioIni > 0 && PrecioFin > 0, PrecioFin / PrecioIni - 1 )
""", PCT, "Productos"),
    ("Productos en catálogo", "DISTINCTCOUNT ( PreciosDiarios[id_producto] )", "#,0", "Catálogo"),
    ("Productos activos", "CALCULATE ( COUNTROWS ( Productos ), Productos[activo] = TRUE () )", "#,0", "Catálogo"),
    ("Altas", "CALCULATE ( COUNTROWS ( Catalogo ), Catalogo[alta_inicial] = FALSE () )", "#,0", "Catálogo"),
    ("Bajas", "CALCULATE ( COUNTROWS ( Catalogo ), USERELATIONSHIP ( Catalogo[fecha_baja], Calendario[Fecha] ) )", "#,0", "Catálogo"),
    ("Nº cambios", f"CALCULATE ( COUNTROWS ( Cambios ), {NO_CAMBIO} )", "#,0", "Cambios"),
    ("Subidas", 'CALCULATE ( COUNTROWS ( Cambios ), Cambios[tipo] = "subida" )', "#,0", "Cambios"),
    ("Bajadas", 'CALCULATE ( COUNTROWS ( Cambios ), Cambios[tipo] = "bajada" )', "#,0", "Cambios"),
    ("% subidas", "DIVIDE ( [Subidas], [Subidas] + [Bajadas] )", PCT, "Cambios"),
    ("Variación media subidas", 'CALCULATE ( AVERAGE ( Cambios[variacion_pct] ), Cambios[tipo] = "subida" )', PCT, "Cambios"),
    ("Variación media bajadas", 'CALCULATE ( AVERAGE ( Cambios[variacion_pct] ), Cambios[tipo] = "bajada" )', PCT, "Cambios"),
    ("Productos con cambios", f"CALCULATE ( DISTINCTCOUNT ( Cambios[id_producto] ), {NO_CAMBIO} )", "#,0", "Cambios"),
    ("Cambios por producto", "DIVIDE ( [Nº cambios], [Productos en catálogo] )", "0.00", "Cambios"),
    ("Días medios con el mismo precio", f"CALCULATE ( AVERAGE ( Cambios[dias_precio_anterior] ), {NO_CAMBIO} )", "0", "Cambios"),
    ("Reduflaciones", "CALCULATE ( COUNTROWS ( Cambios ), Cambios[reduflacion] = TRUE () )", "#,0", "Cambios"),
    ("Rebajas temporales", 'CALCULATE ( [Bajadas], Cambios[resultado_bajada] = "rebaja temporal" )', "#,0", "Cambios"),
    ("Bajadas consolidadas", 'CALCULATE ( [Bajadas], Cambios[resultado_bajada] = "bajada consolidada" )', "#,0", "Cambios"),
    ("Coste cesta", CESTA_FINAL, EUR, "Cesta"),
    ("Coste cesta inicial", CESTA_INICIAL, EUR, "Cesta"),
    ("Variación cesta %", "VAR A = [Coste cesta] VAR B = [Coste cesta inicial] RETURN IF ( B > 0, A / B - 1 )", PCT, "Cesta"),
    ("IPC alimentos España", ipc_measure("Nacional"), "0.0", "IPC"),
    ("IPC alimentos C. Valenciana", ipc_measure("Comunitat Valenciana"), "0.0", "IPC"),
]

RELATIONSHIPS = [
    ("PreciosDiarios", "id_producto", "Productos", "id_producto", True),
    ("PreciosDiarios", "fecha", "Calendario", "Fecha", True),
    ("Cambios", "id_producto", "Productos", "id_producto", True),
    ("Cambios", "fecha", "Calendario", "Fecha", True),
    ("Catalogo", "id_producto", "Productos", "id_producto", True),
    ("Catalogo", "fecha_alta", "Calendario", "Fecha", True),
    ("Catalogo", "fecha_baja", "Calendario", "Fecha", False),
]


def table_tmdl(name: str, m: str, columns: list) -> str:
    lines = [f"table {q(name)}", f"\tlineageTag: {tag('t', name)}", ""]
    for col, dtype, fmt, opts in columns:
        lines.append(f"\tcolumn {q(col)}")
        lines.append(f"\t\tdataType: {dtype}")
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        if opts.get("hidden"):
            lines.append("\t\tisHidden")
        lines.append(f"\t\tlineageTag: {tag('c', name, col)}")
        lines.append("\t\tsummarizeBy: none")
        lines.append(f"\t\tsourceColumn: {col}")
        if opts.get("sortBy"):
            lines.append(f"\t\tsortByColumn: {q(opts['sortBy'])}")
        lines.append("")
        if dtype == DT:
            lines.append("\t\tannotation UnderlyingDateTimeDataType = Date")
            lines.append("")
    lines.append(f"\tpartition {q(name)} = m")
    lines.append("\t\tmode: import")
    lines.append("\t\tsource =")
    lines.append(indent(m, 4))
    lines.append("")
    lines.append("\tannotation PBI_ResultType = Table")
    return "\n".join(lines) + "\n"


def measures_tmdl() -> str:
    lines = ["table Medidas", f"\tlineageTag: {tag('t', 'Medidas')}", ""]
    for name, dax, fmt, folder in MEASURES:
        lines.append(f"\tmeasure {q(name)} =")
        lines.append(indent(dax, 3))
        lines.append(f"\t\tformatString: {fmt}")
        lines.append(f"\t\tdisplayFolder: {folder}")
        lines.append(f"\t\tlineageTag: {tag('m', name)}")
        lines.append("")
    lines += [
        "\tcolumn Columna",
        "\t\tdataType: string",
        "\t\tisHidden",
        f"\t\tlineageTag: {tag('c', 'Medidas', 'Columna')}",
        "\t\tsummarizeBy: none",
        "\t\tsourceColumn: Columna",
        "",
        "\tpartition Medidas = m",
        "\t\tmode: import",
        "\t\tsource =",
        indent('#table(type table [Columna = text], {})', 4),
        "",
        "\tannotation PBI_ResultType = Table",
    ]
    return "\n".join(lines) + "\n"


def write_model(base: Path) -> None:
    model = base / f"{NAME}.SemanticModel"
    definition = model / "definition"
    (definition / "tables").mkdir(parents=True)
    write_json(model / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.0",
        "settings": {},
    })
    (definition / "database.tmdl").write_text(
        "database\n\tcompatibilityLevel: 1600\n", encoding="utf-8")
    order = list(TABLES) + ["Medidas"]
    model_lines = [
        "model Model",
        "\tculture: es-ES",
        "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tsourceQueryCulture: es-ES",
        "\tdataAccessOptions",
        "\t\tlegacyRedirects",
        "\t\treturnErrorValuesAsNull",
        "",
        f"annotation PBI_QueryOrder = {json.dumps(['LeerCsv'] + order, ensure_ascii=False)}",
        "",
        "annotation __PBI_TimeIntelligenceEnabled = 0",
        "",
    ] + [f"ref table {q(t)}" for t in order]
    (definition / "model.tmdl").write_text("\n".join(model_lines) + "\n", encoding="utf-8")

    expr = [
        "expression LeerCsv =",
        indent(M_LEER_CSV, 2),
        f"\tlineageTag: {tag('e', 'LeerCsv')}",
        "",
        "\tannotation PBI_ResultType = Function",
    ]
    (definition / "expressions.tmdl").write_text("\n".join(expr) + "\n", encoding="utf-8")

    for name, (m, columns) in TABLES.items():
        (definition / "tables" / f"{name}.tmdl").write_text(
            table_tmdl(name, m, columns), encoding="utf-8")
    (definition / "tables" / "Medidas.tmdl").write_text(measures_tmdl(), encoding="utf-8")

    rel = []
    for f_table, f_col, t_table, t_col, active in RELATIONSHIPS:
        rel.append(f"relationship {tag('r', f_table, f_col, t_table)}")
        if not active:
            rel.append("\tisActive: false")
        rel.append(f"\tfromColumn: {q(f_table)}.{q(f_col)}")
        rel.append(f"\ttoColumn: {q(t_table)}.{q(t_col)}")
        rel.append("")
    (definition / "relationships.tmdl").write_text("\n".join(rel), encoding="utf-8")


# ---------------------------------------------------------------------------
# Informe (PBIR)
# ---------------------------------------------------------------------------

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
W, H = 1280, 720


def col(entity: str, prop: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def mea(prop: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "Medidas"}}, "Property": prop}}


def ref(field: dict) -> str:
    kind = "Column" if "Column" in field else "Measure"
    entity = field[kind]["Expression"]["SourceRef"]["Entity"]
    return f"{entity}.{field[kind]['Property']}"


def lit(value: str) -> dict:
    return {"expr": {"Literal": {"Value": value}}}


class Page:
    def __init__(self, key: str, title: str, subtitle: str, slicers: bool = True) -> None:
        self.key = key
        self.title = title
        self.visuals: list[dict] = []
        self.add_text(title, subtitle)
        if slicers:
            self.add("slicer", 10, 70, 420, 60, {"Values": [col("Calendario", "Fecha")]},
                     objects={"data": [{"properties": {"mode": lit("'Between'")}}]},
                     title="Periodo")
            self.add("slicer", 440, 70, 300, 60, {"Values": [col("Productos", "categoria")]},
                     objects={"data": [{"properties": {"mode": lit("'Dropdown'")}}]},
                     title="Categoría")
            self.add("slicer", 750, 70, 260, 60, {"Values": [col("Productos", "Tipo de marca")]},
                     objects={"data": [{"properties": {"mode": lit("'Dropdown'")}}]},
                     title="Tipo de marca")

    def add_text(self, title: str, subtitle: str) -> None:
        paragraphs = [
            {"textRuns": [{"value": title, "textStyle": {"fontSize": "20pt", "fontWeight": "bold",
                                                          "color": "#1B5E20"}}]},
            {"textRuns": [{"value": subtitle, "textStyle": {"fontSize": "10pt", "color": "#555555"}}]},
        ]
        self.visuals.append(self._container(10, 5, W - 20, 62, {
            "visualType": "textbox",
            "objects": {"general": [{"properties": {"paragraphs": paragraphs}}]},
        }))

    def add(self, vtype: str, x: int, y: int, w: int, h: int, buckets: dict, *, title: str | None = None,
            sort: tuple[dict, str] | None = None, filters: list | None = None,
            objects: dict | None = None) -> None:
        query_state = {
            bucket: {"projections": [
                {"field": f, "queryRef": ref(f), "nativeQueryRef": ref(f).split(".", 1)[1]}
                for f in fields
            ]}
            for bucket, fields in buckets.items()
        }
        visual: dict = {"visualType": vtype, "query": {"queryState": query_state},
                        "drillFilterOtherVisuals": True}
        if sort:
            visual["query"]["sortDefinition"] = {
                "sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": True}
        if objects:
            visual["objects"] = objects
        if title:
            visual["visualContainerObjects"] = {"title": [{"properties": {
                "show": lit("true"), "text": lit("'" + title.replace("'", "''") + "'")}}]}
        container = self._container(x, y, w, h, visual)
        if filters:
            container["filterConfig"] = {"filters": filters}
        self.visuals.append(container)

    def _container(self, x: int, y: int, w: int, h: int, visual: dict) -> dict:
        n = len(self.visuals)
        return {
            "$schema": f"{SCHEMA}/visualContainer/1.0.0/schema.json",
            "name": f"{self.key}v{n:02d}",
            "position": {"x": x, "y": y, "z": n * 1000, "width": w, "height": h, "tabOrder": n},
            "visual": visual,
        }


def bool_filter(name: str, entity: str, prop: str) -> dict:
    return {
        "name": name,
        "field": col(entity, prop),
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}},
                                            "Property": prop}}],
                "Values": [[{"Literal": {"Value": "true"}}]],
            }}}],
        },
    }


def build_pages() -> list[Page]:
    fecha = col("Calendario", "Fecha")
    categoria = col("Productos", "categoria")
    top = 140
    pages = []

    p = Page("resumen", "Evolución de precios de Mercadona",
             "Valencia (CP 46001). Índice base 100 = primer día del periodo elegido. "
             "En productos a peso se compara el precio por kg.")
    cards = ["Índice de precios", "Variación índice %", "Productos en catálogo", "Nº cambios",
             "Reduflaciones"]
    for i, m in enumerate(cards):
        p.add("card", 10 + i * 254, top, 244, 100, {"Values": [mea(m)]})
    p.add("lineChart", 10, top + 110, W - 20, 460,
          {"Category": [fecha], "Y": [mea("Índice de precios"), mea("Índice precio por kg-l")]},
          title="Índice de precios (base 100)")
    pages.append(p)

    p = Page("categorias", "Categorías", "Variación del índice de cada categoría en el periodo.")
    p.add("clusteredBarChart", 10, top, 620, 570, {"Category": [categoria],
          "Y": [mea("Variación índice %")]}, title="Variación por categoría",
          sort=(mea("Variación índice %"), "Descending"))
    p.add("pivotTable", 640, top, 630, 570, {
        "Rows": [categoria, col("Productos", "subcategoria")],
        "Values": [mea("Variación índice %"), mea("Nº cambios"), mea("Productos en catálogo")],
    }, title="Categoría y subcategoría")
    pages.append(p)

    p = Page("productos", "Productos que más suben y bajan",
             "Ordena por cualquier columna. La variación compara el precio por kg en productos a peso.")
    p.add("tableEx", 10, top, W - 20, 570, {"Values": [
        col("Productos", "producto"), col("Productos", "marca"), col("Productos", "subcategoria"),
        col("Productos", "unidad_venta"), mea("Precio inicial"), mea("Precio final"),
        mea("Variación producto %"), mea("Nº cambios")]},
        sort=(mea("Variación producto %"), "Descending"))
    pages.append(p)

    p = Page("frecuencia", "Frecuencia de cambios", "Qué productos y categorías cambian más de precio.")
    for i, m in enumerate(["Nº cambios", "% subidas", "Productos con cambios",
                           "Días medios con el mismo precio"]):
        p.add("card", 10 + i * 317, top, 307, 100, {"Values": [mea(m)]})
    p.add("clusteredBarChart", 10, top + 110, 620, 460, {"Category": [categoria],
          "Y": [mea("Cambios por producto")]}, title="Cambios por producto",
          sort=(mea("Cambios por producto"), "Descending"))
    p.add("tableEx", 640, top + 110, 630, 460, {"Values": [
        col("Productos", "producto"), mea("Nº cambios"), mea("Subidas"), mea("Bajadas"),
        mea("Días medios con el mismo precio")]}, sort=(mea("Nº cambios"), "Descending"))
    pages.append(p)

    p = Page("patrones", "Cuándo y cuánto suben",
             "Oleadas de cambios, día de la semana, tamaño del cambio y precios psicológicos.")
    p.add("clusteredColumnChart", 10, top, W - 20, 270, {"Category": [fecha],
          "Y": [mea("Subidas"), mea("Bajadas")]}, title="Cambios por día (oleadas)")
    p.add("clusteredColumnChart", 10, top + 280, 413, 290,
          {"Category": [col("Calendario", "Día semana")], "Y": [mea("Subidas"), mea("Bajadas")]},
          title="Por día de la semana")
    p.add("clusteredColumnChart", 433, top + 280, 413, 290,
          {"Category": [col("Cambios", "Tramo variación")], "Y": [mea("Nº cambios")]},
          title="Tamaño del cambio")
    p.add("clusteredColumnChart", 856, top + 280, 414, 290,
          {"Category": [col("Productos", "Terminación precio")], "Y": [mea("Productos activos")]},
          title="Último dígito del precio actual")
    pages.append(p)

    p = Page("marcas", "Marca propia frente a otras marcas",
             "Hacendado, Deliplus, Bosque Verde, Compy y Solcare frente al resto.")
    p.add("lineChart", 10, top, 820, 570, {"Category": [fecha], "Y": [mea("Índice de precios")],
          "Series": [col("Productos", "Tipo de marca")]}, title="Índice por tipo de marca")
    p.add("clusteredBarChart", 840, top, 430, 280, {"Category": [col("Productos", "Tipo de marca")],
          "Y": [mea("Variación índice %")]}, title="Variación en el periodo")
    p.add("clusteredBarChart", 840, top + 290, 430, 280, {"Category": [col("Productos", "Tipo de marca")],
          "Y": [mea("% subidas"), mea("Cambios por producto")]}, title="Subidas y cambios")
    pages.append(p)

    p = Page("reduflacion", "Reduflación y rebajas",
             "Reduflación: menos cantidad y sube el precio por kg/l. Rebaja temporal: el precio "
             "vuelve a subir en 30 días o menos.")
    p.add("tableEx", 10, top, W - 20, 250, {"Values": [
        col("Productos", "producto"), col("Cambios", "fecha"), col("Cambios", "cantidad_anterior"),
        col("Cambios", "cantidad_nueva"), col("Cambios", "precio_anterior"),
        col("Cambios", "precio_nuevo"), col("Cambios", "variacion_referencia_pct")]},
        title="Casos de reduflación",
        filters=[bool_filter("soloReduflacion", "Cambios", "reduflacion")])
    p.add("donutChart", 10, top + 260, 420, 310, {"Category": [col("Cambios", "resultado_bajada")],
          "Y": [mea("Bajadas")]}, title="¿Qué pasa con las bajadas?")
    p.add("lineChart", 440, top + 260, 830, 310, {"Category": [fecha],
          "Y": [mea("Índice de precios"), mea("Índice precio por kg-l")]},
          title="Precio comparable frente a precio por kg/l")
    pages.append(p)

    p = Page("catalogo", "Catálogo: altas y bajas", "Productos que entran y salen del surtido.")
    p.add("clusteredColumnChart", 10, top, 620, 280, {"Category": [col("Calendario", "Mes")],
          "Y": [mea("Altas"), mea("Bajas")]}, title="Altas y bajas por mes")
    p.add("lineChart", 640, top, 630, 280, {"Category": [fecha], "Y": [mea("Productos en catálogo")]},
          title="Productos en catálogo")
    p.add("clusteredBarChart", 10, top + 290, W - 20, 280, {"Category": [categoria],
          "Y": [mea("Altas"), mea("Bajas")]}, title="Altas y bajas por categoría",
          sort=(mea("Altas"), "Descending"))
    pages.append(p)

    p = Page("cesta", "Cesta de la compra",
             "Cesta tipo definida en data/cesta.csv (edítala con tus productos).", slicers=False)
    p.add("slicer", 10, 70, 420, 60, {"Values": [fecha]},
          objects={"data": [{"properties": {"mode": lit("'Between'")}}]}, title="Periodo")
    for i, m in enumerate(["Coste cesta inicial", "Coste cesta", "Variación cesta %"]):
        p.add("card", 10 + i * 424, top, 414, 100, {"Values": [mea(m)]})
    p.add("lineChart", 10, top + 110, 620, 460, {"Category": [fecha], "Y": [mea("Coste cesta")]},
          title="Coste de la cesta")
    p.add("tableEx", 640, top + 110, 630, 460, {"Values": [
        col("Cesta", "descripcion"), col("Cesta", "unidades"), mea("Coste cesta inicial"),
        mea("Coste cesta"), mea("Variación cesta %")]}, sort=(mea("Variación cesta %"), "Descending"))
    pages.append(p)

    p = Page("ipc", "Mercadona frente al IPC",
             "IPC de alimentos y bebidas no alcohólicas (INE), rebasado a 100 en el primer mes "
             "del periodo. Mercadona: índice al final de cada mes.", slicers=False)
    p.add("slicer", 10, 70, 420, 60, {"Values": [fecha]},
          objects={"data": [{"properties": {"mode": lit("'Between'")}}]}, title="Periodo")
    p.add("lineChart", 10, top, W - 20, 570, {"Category": [col("Calendario", "Mes")], "Y": [
        mea("Índice de precios"), mea("IPC alimentos España"), mea("IPC alimentos C. Valenciana")]},
        title="Índice Mercadona frente a IPC de alimentos")
    pages.append(p)
    return pages


THEME = {
    "name": "CY24SU10",
    "dataColors": ["#2E7D32", "#F9A825", "#1565C0", "#C62828", "#6A1B9A", "#00838F",
                   "#EF6C00", "#5D4037"],
    "background": "#FFFFFF",
    "foreground": "#212121",
    "tableAccent": "#2E7D32",
}


def write_report(base: Path) -> None:
    report = base / f"{NAME}.Report"
    definition = report / "definition"
    (definition / "pages").mkdir(parents=True)
    write_json(report / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}},
    })
    write_json(definition / "version.json", {
        "$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    write_json(definition / "report.json", {
        "$schema": f"{SCHEMA}/report/1.0.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.59",
                                          "type": "SharedResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [
            {"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True},
    })
    write_json(report / "StaticResources" / "SharedResources" / "BaseThemes" / "CY24SU10.json", THEME)

    pages = build_pages()
    write_json(definition / "pages" / "pages.json", {
        "$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.key for p in pages], "activePageName": pages[0].key})
    for p in pages:
        folder = definition / "pages" / p.key
        write_json(folder / "page.json", {
            "$schema": f"{SCHEMA}/page/1.0.0/schema.json", "name": p.key,
            "displayName": p.title if len(p.title) < 40 else p.title[:39],
            "displayOption": "FitToPage", "height": H, "width": W})
        for v in p.visuals:
            write_json(folder / "visuals" / v["name"] / "visual.json", v)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    write_json(OUT / f"{NAME}.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0",
        "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True},
    })
    write_model(OUT)
    write_report(OUT)
    (OUT / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")
    print(f"Proyecto generado en {OUT}")


if __name__ == "__main__":
    main()
