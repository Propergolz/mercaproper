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
        "peso_variable", "formato_envase", "unidad_venta", "url_imagen", "categoria", "subcategoria",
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
        ("id_producto", S, None, {}), ("Producto", S, None, {"src": "producto"}),
        ("Marca", S, None, {"src": "marca"}),
        ("Tipo de marca", S, None, {}), ("peso_variable", B, None, {}),
        ("formato_envase", S, None, {}), ("Formato", S, None, {"src": "unidad_venta"}),
        ("Imagen", S, None, {"src": "url_imagen", "category": "ImageUrl"}),
        ("Categoría", S, None, {"src": "categoria"}),
        ("Subcategoría", S, None, {"src": "subcategoria"}),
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
        ("id_producto", S, None, {}), ("Fecha del cambio", DT, DATE, {"src": "fecha"}),
        ("peso_variable", B, None, {}),
        ("Precio antes", D, EUR, {"src": "precio_anterior"}),
        ("Precio ahora", D, EUR, {"src": "precio_nuevo"}),
        ("diferencia", D, EUR, {}), ("variacion_pct", D, PCT, {}),
        ("precio_referencia_anterior", D, EUR, {}), ("precio_referencia_nuevo", D, EUR, {}),
        ("Variación precio por kg-l", D, PCT, {"src": "variacion_referencia_pct"}),
        ("Cantidad antes", D, "0.###", {"src": "cantidad_anterior"}),
        ("Cantidad ahora", D, "0.###", {"src": "cantidad_nueva"}), ("formato_cantidad", S, None, {}),
        ("tipo", S, None, {}), ("cambio_cantidad", B, None, {}), ("reduflacion", B, None, {}),
        ("dias_precio_anterior", I, "0", {}), ("tras_ausencia", B, None, {}),
        ("Resultado bajada", S, None, {"src": "resultado_bajada"}),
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
        ("id_producto", S, None, {}), ("Unidades", D, "0.##", {"src": "unidades"}),
        ("Producto de la cesta", S, None, {"src": "descripcion"}),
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


def cesta_measure(final: bool) -> str:
    if final:
        fecha = "VAR FechaRef = CALCULATE ( MAX ( PreciosDiarios[fecha] ), REMOVEFILTERS ( Productos ) )"
        pick, cond = "MAX", "<="
    else:
        fecha = ("VAR FechaRef = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ), "
                 "REMOVEFILTERS ( Productos ) )")
        pick, cond = "MIN", ">="
    return f"""
{fecha}
RETURN
    SUMX (
        Cesta,
        VAR Id = Cesta[id_producto]
        VAR FechaPrecio =
            CALCULATE (
                {pick} ( PreciosDiarios[fecha] ),
                REMOVEFILTERS ( Calendario ), REMOVEFILTERS ( Productos ),
                PreciosDiarios[id_producto] = Id, PreciosDiarios[fecha] {cond} FechaRef
            )
        VAR Precio =
            CALCULATE (
                MAX ( PreciosDiarios[precio] ),
                REMOVEFILTERS ( Calendario ), REMOVEFILTERS ( Productos ),
                PreciosDiarios[id_producto] = Id, PreciosDiarios[fecha] = FechaPrecio
            )
        RETURN Cesta[Unidades] * Precio
    )
"""


CESTA_FINAL = cesta_measure(True)
CESTA_INICIAL = cesta_measure(False)

# (nombre, DAX, formato, carpeta)
MEASURES = [
    ("Fecha base", "CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )", DATE, "Fechas"),
    ("Fecha final", "MAX ( PreciosDiarios[fecha] )", DATE, "Fechas"),
    ("Precio medio", "AVERAGE ( PreciosDiarios[precio] )", EUR, "Productos"),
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
    ("Rebajas temporales", 'CALCULATE ( [Bajadas], Cambios[Resultado bajada] = "rebaja temporal" )', "#,0", "Cambios"),
    ("Bajadas consolidadas", 'CALCULATE ( [Bajadas], Cambios[Resultado bajada] = "bajada consolidada" )', "#,0", "Cambios"),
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
    ("Cambios", "Fecha del cambio", "Calendario", "Fecha", True),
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
        lines.append(f"\t\tsourceColumn: {opts.get('src', col)}")
        if opts.get("category"):
            lines.append(f"		dataCategory: {opts['category']}")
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
    (definition / "tables").mkdir(parents=True, exist_ok=True)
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

# Kit de marca Ayuda Excel
VERDE_900, VERDE_700, VERDE_500, VERDE_100 = "#0A5848", "#0D6B57", "#108261", "#E5EFE9"
MOSTAZA, CREMA, BLANCO, TINTA = "#F0B44C", "#F8F6F0", "#FFFFFF", "#17241F"
LINEA, MELOCOTON, ROJIZO = "#DFE5E1", "#F8E2D8", "#C4532D"
TITULAR, TEXTO = "Montserrat", "Lato"

LOGO_FILE = "logo-ayuda-excel-color.png"
THEME_FILE = "AyudaExcel.json"

# Rejilla: márgenes de 24 px, separación de 16 px
M, G = 24, 16
CW = W - 2 * M          # ancho útil
Y0, Y1 = 104, 664       # zona de contenido
CH = Y1 - Y0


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


def text(value: str) -> dict:
    return lit("'" + value.replace("'", "''") + "'")


def split(n: int, total: int = CW, gap: int = G) -> int:
    return (total - gap * (n - 1)) // n


def slicer_objects(mode: str, search: bool = False) -> dict:
    objects = {"data": [{"properties": {"mode": lit(f"'{mode}'")}}]}
    if search:
        objects["general"] = [{"properties": {"selfFilterEnabled": lit("true")}}]
    return objects


class Page:
    def __init__(self, key: str, number: int, display: str, title: str, subtitle: str,
                 slicers: tuple[str, ...] = ("fecha", "categoria", "marca")) -> None:
        self.key = key
        self.display = display
        self.visuals: list[dict] = []
        self._header(title, subtitle)
        self._slicers(slicers)
        self._footer(number)

    # -- piezas fijas -------------------------------------------------------
    def _header(self, title: str, subtitle: str) -> None:
        paragraphs = [
            {"textRuns": [{"value": "MERCADONA · VALENCIA", "textStyle": {
                "fontFamily": TITULAR, "fontSize": "9pt", "fontWeight": "bold", "color": VERDE_500}}]},
            {"textRuns": [{"value": title, "textStyle": {
                "fontFamily": TITULAR, "fontSize": "20pt", "fontWeight": "bold", "color": VERDE_900}}]},
            {"textRuns": [{"value": subtitle, "textStyle": {
                "fontFamily": TEXTO, "fontSize": "10pt", "color": TINTA}}]},
        ]
        self._raw(M, 8, 640, 90, {"visualType": "textbox",
                                  "objects": {"general": [{"properties": {"paragraphs": paragraphs}}]}})

    def _slicers(self, which: tuple[str, ...]) -> None:
        spec = {
            "fecha": (250, col("Calendario", "Fecha"), "Between"),
            "categoria": (160, col("Productos", "Categoría"), "Dropdown"),
            "marca": (142, col("Productos", "Tipo de marca"), "Dropdown"),
        }
        x = W - M
        for key in reversed(("fecha", "categoria", "marca")):
            if key not in which:
                continue
            width, field, mode = spec[key]
            x -= width
            self.add("slicer", x, 20, width, 64, {"Values": [field]},
                     objects=slicer_objects(mode))
            x -= 12

    def _footer(self, number: int) -> None:
        self._raw(M, 676, 92, 36, {"visualType": "image", "objects": {
            "general": [{"properties": {"imageUrl": {"expr": {"ResourcePackageItem": {
                "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": LOGO_FILE}}}}}],
            "imageScaling": [{"properties": {"imageScalingType": lit("'Fit'")}}],
        }})
        paragraphs = [{"horizontalTextAlignment": "right", "textRuns": [
            {"value": "Datos: tienda.mercadona.es (CP 46001) e INE  ·  ", "textStyle": {
                "fontFamily": TEXTO, "fontSize": "8pt", "color": "#5B6B64"}},
            {"value": f"{number:02d}", "textStyle": {
                "fontFamily": TITULAR, "fontSize": "9pt", "fontWeight": "bold", "color": VERDE_900}},
        ]}]
        self._raw(W - M - 500, 680, 500, 30, {"visualType": "textbox",
                                              "objects": {"general": [{"properties": {"paragraphs": paragraphs}}]}})

    # -- visuales -----------------------------------------------------------
    def add(self, vtype: str, x: int, y: int, w: int, h: int, buckets: dict, *,
            title: str | None = None, sort: tuple[dict, str] | None = None,
            filters: list | None = None, objects: dict | None = None) -> None:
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
                "show": lit("true"), "text": text(title)}}]}
        self._raw(x, y, w, h, visual, filters)

    def cards(self, measures: list[str], y: int = Y0, h: int = 96) -> None:
        w = split(len(measures))
        for i, m in enumerate(measures):
            self.add("card", M + i * (w + G), y, w, h, {"Values": [mea(m)]})

    def _raw(self, x: int, y: int, w: int, h: int, visual: dict, filters: list | None = None) -> None:
        n = len(self.visuals)
        container = {
            "$schema": f"{SCHEMA}/visualContainer/1.0.0/schema.json",
            "name": f"{self.key}v{n:02d}",
            "position": {"x": x, "y": y, "z": n * 1000, "width": w, "height": h, "tabOrder": n},
            "visual": visual,
        }
        if filters:
            container["filterConfig"] = {"filters": filters}
        self.visuals.append(container)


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


def table_objects(image_height: int | None = None) -> dict | None:
    if image_height is None:
        return None
    return {"grid": [{"properties": {"imageHeight": lit(f"{image_height}D")}}]}


def build_pages() -> list[Page]:
    fecha = col("Calendario", "Fecha")
    categoria = col("Productos", "Categoría")
    marca_tipo = col("Productos", "Tipo de marca")
    half = split(2)
    pages: list[Page] = []

    def page(*args, **kwargs) -> Page:
        p = Page(*args, **kwargs)
        pages.append(p)
        return p

    p = page("resumen", 1, "Resumen", "¿Cuánto han subido los precios?",
             "Índice base 100 el primer día del periodo. En productos a peso se compara el precio por kg.")
    p.cards(["Índice de precios", "Variación índice %", "Productos en catálogo", "Nº cambios",
             "Reduflaciones"])
    p.add("lineChart", M, Y0 + 112, CW, CH - 112,
          {"Category": [fecha], "Y": [mea("Índice de precios"), mea("Índice precio por kg-l")]},
          title="Índice de precios (base 100)")

    p = page("categorias", 2, "Categorías", "Categorías",
             "Variación del índice de cada categoría en el periodo elegido.")
    p.add("clusteredBarChart", M, Y0, half, CH, {"Category": [categoria],
          "Y": [mea("Variación índice %")]}, title="Variación por categoría",
          sort=(mea("Variación índice %"), "Descending"))
    p.add("pivotTable", M + half + G, Y0, half, CH, {
        "Rows": [categoria, col("Productos", "Subcategoría")],
        "Values": [mea("Variación índice %"), mea("Nº cambios"), mea("Productos en catálogo")],
    }, title="Categoría y subcategoría")

    p = page("productos", 3, "Rankings", "Los que más suben y los que más bajan",
             "Ordena por cualquier columna. En productos a peso la variación es del precio por kg.")
    p.add("tableEx", M, Y0, CW, CH, {"Values": [
        col("Productos", "Imagen"), col("Productos", "Producto"), col("Productos", "Marca"),
        col("Productos", "Subcategoría"), col("Productos", "Formato"), mea("Precio inicial"),
        mea("Precio final"), mea("Variación producto %"), mea("Nº cambios")]},
        sort=(mea("Variación producto %"), "Descending"), objects=table_objects(40))

    p = page("evolucion", 4, "Evolución por producto", "Evolución por categoría y producto",
             "Elige una categoría, una subcategoría o productos concretos. Puedes buscar por nombre.",
             slicers=("fecha", "marca"))
    left = 280
    p.add("slicer", M, Y0, left, 64, {"Values": [categoria]}, objects=slicer_objects("Dropdown"))
    p.add("slicer", M, Y0 + 76, left, 64, {"Values": [col("Productos", "Subcategoría")]},
          objects=slicer_objects("Dropdown"))
    p.add("slicer", M, Y0 + 152, left, CH - 152, {"Values": [col("Productos", "Producto")]},
          objects=slicer_objects("Basic", search=True))
    rx, rw = M + left + G, CW - left - G
    p.add("tableEx", rx, Y0, rw, 250, {"Values": [
        col("Productos", "Imagen"), col("Productos", "Producto"), col("Productos", "Marca"),
        col("Productos", "Formato"), mea("Precio inicial"), mea("Precio final"),
        mea("Variación producto %")]},
        sort=(mea("Variación producto %"), "Descending"), objects=table_objects(64),
        title="Productos de la selección")
    rhalf = split(2, rw)
    p.add("lineChart", rx, Y0 + 266, rhalf, CH - 266, {"Category": [fecha],
          "Y": [mea("Precio medio")], "Series": [col("Productos", "Producto")]},
          title="Precio de cada producto (€)")
    p.add("lineChart", rx + rhalf + G, Y0 + 266, rhalf, CH - 266, {"Category": [fecha],
          "Y": [mea("Índice de precios"), mea("Índice precio por kg-l")]},
          title="Índice de la selección (base 100)")

    p = page("frecuencia", 5, "Frecuencia", "¿Cada cuánto cambian los precios?",
             "Qué productos y categorías cambian más de precio.")
    p.cards(["Nº cambios", "% subidas", "Productos con cambios", "Días medios con el mismo precio"])
    p.add("clusteredBarChart", M, Y0 + 112, half, CH - 112, {"Category": [categoria],
          "Y": [mea("Cambios por producto")]}, title="Cambios por producto",
          sort=(mea("Cambios por producto"), "Descending"))
    p.add("tableEx", M + half + G, Y0 + 112, half, CH - 112, {"Values": [
        col("Productos", "Producto"), mea("Nº cambios"), mea("Subidas"), mea("Bajadas"),
        mea("Días medios con el mismo precio")]}, sort=(mea("Nº cambios"), "Descending"),
        title="Productos que más cambian")

    p = page("patrones", 6, "Cuándo y cuánto", "¿Cuándo y cuánto suben?",
             "Oleadas de cambios, día de la semana, tamaño del cambio y precios psicológicos.")
    p.add("clusteredColumnChart", M, Y0, CW, 260, {"Category": [fecha],
          "Y": [mea("Subidas"), mea("Bajadas")]}, title="Cambios por día (oleadas)")
    third = split(3)
    yb = Y0 + 276
    p.add("clusteredColumnChart", M, yb, third, CH - 276,
          {"Category": [col("Calendario", "Día semana")], "Y": [mea("Subidas"), mea("Bajadas")]},
          title="Por día de la semana")
    p.add("clusteredColumnChart", M + third + G, yb, third, CH - 276,
          {"Category": [col("Cambios", "Tramo variación")], "Y": [mea("Nº cambios")]},
          title="Tamaño del cambio")
    p.add("clusteredColumnChart", M + 2 * (third + G), yb, third, CH - 276,
          {"Category": [col("Productos", "Terminación precio")], "Y": [mea("Productos activos")]},
          title="Último dígito del precio actual")

    p = page("marcas", 7, "Marca propia", "Marca propia frente a otras marcas",
             "Hacendado, Deliplus, Bosque Verde, Compy y Solcare frente al resto.")
    wide = 816
    p.add("lineChart", M, Y0, wide, CH, {"Category": [fecha], "Y": [mea("Índice de precios")],
          "Series": [marca_tipo]}, title="Índice por tipo de marca")
    sx, sw = M + wide + G, CW - wide - G
    sh = (CH - G) // 2
    p.add("clusteredBarChart", sx, Y0, sw, sh, {"Category": [marca_tipo],
          "Y": [mea("Variación índice %")]}, title="Variación en el periodo")
    p.add("clusteredBarChart", sx, Y0 + sh + G, sw, sh, {"Category": [marca_tipo],
          "Y": [mea("% subidas")]}, title="Qué parte de los cambios son subidas")

    p = page("reduflacion", 8, "Reduflación", "Reduflación y rebajas",
             "Reduflación: menos cantidad y sube el precio por kg/l. Rebaja temporal: el precio "
             "vuelve a subir en 30 días o menos.")
    p.add("tableEx", M, Y0, CW, 250, {"Values": [
        col("Productos", "Imagen"), col("Productos", "Producto"), col("Cambios", "Fecha del cambio"),
        col("Cambios", "Cantidad antes"), col("Cambios", "Cantidad ahora"),
        col("Cambios", "Precio antes"), col("Cambios", "Precio ahora"),
        col("Cambios", "Variación precio por kg-l")]},
        title="Casos de reduflación", objects=table_objects(40),
        filters=[bool_filter("soloReduflacion", "Cambios", "reduflacion")])
    p.add("donutChart", M, Y0 + 266, 400, CH - 266, {"Category": [col("Cambios", "Resultado bajada")],
          "Y": [mea("Bajadas")]}, title="¿Qué pasa después de una bajada?")
    p.add("lineChart", M + 400 + G, Y0 + 266, CW - 400 - G, CH - 266, {"Category": [fecha],
          "Y": [mea("Índice de precios"), mea("Índice precio por kg-l")]},
          title="Precio comparable frente a precio por kg/l")

    p = page("catalogo", 9, "Catálogo", "Altas y bajas del catálogo",
             "Productos que entran y salen del surtido.")
    hh = (CH - G) // 2
    p.add("clusteredColumnChart", M, Y0, half, hh, {"Category": [col("Calendario", "Mes")],
          "Y": [mea("Altas"), mea("Bajas")]}, title="Altas y bajas por mes")
    p.add("lineChart", M + half + G, Y0, half, hh, {"Category": [fecha],
          "Y": [mea("Productos en catálogo")]}, title="Productos en catálogo")
    p.add("clusteredBarChart", M, Y0 + hh + G, CW, hh, {"Category": [categoria],
          "Y": [mea("Altas"), mea("Bajas")]}, title="Altas y bajas por categoría",
          sort=(mea("Altas"), "Descending"))

    p = page("cesta", 10, "Cesta", "¿Cuánto cuesta la cesta de la compra?",
             "Cesta tipo de data/cesta.csv: cámbiala por tus productos.", slicers=("fecha",))
    p.cards(["Coste cesta inicial", "Coste cesta", "Variación cesta %"])
    p.add("lineChart", M, Y0 + 112, half, CH - 112, {"Category": [fecha], "Y": [mea("Coste cesta")]},
          title="Coste de la cesta (€)")
    p.add("tableEx", M + half + G, Y0 + 112, half, CH - 112, {"Values": [
        col("Cesta", "Producto de la cesta"), col("Cesta", "Unidades"), mea("Coste cesta inicial"),
        mea("Coste cesta"), mea("Variación cesta %")]},
        sort=(mea("Variación cesta %"), "Descending"), title="Detalle de la cesta")

    p = page("ipc", 11, "IPC", "Mercadona frente al IPC",
             "IPC de alimentos (INE) con base 100 en el primer mes del periodo. Mercadona: índice "
             "a final de cada mes.", slicers=("fecha",))
    p.add("lineChart", M, Y0, CW, CH, {"Category": [col("Calendario", "Mes")], "Y": [
        mea("Índice de precios"), mea("IPC alimentos España"), mea("IPC alimentos C. Valenciana")]},
        title="Índice Mercadona frente a IPC de alimentos")
    return pages


def solid(color: str) -> dict:
    return {"solid": {"color": color}}


CONTAINER = {
    "background": [{"show": True, "color": solid(BLANCO), "transparency": 0}],
    "border": [{"show": True, "color": solid(LINEA), "radius": 12}],
    "dropShadow": [{"show": False}],
    "padding": [{"top": 10, "bottom": 10, "left": 14, "right": 14}],
    "title": [{"show": True, "fontColor": solid(VERDE_900), "fontFamily": TITULAR,
               "fontSize": 11, "bold": True, "alignment": "left"}],
}
NO_CONTAINER = {
    "background": [{"show": False}],
    "border": [{"show": False}],
    "dropShadow": [{"show": False}],
    "title": [{"show": False}],
    "visualHeader": [{"show": False}],
}
TABLE_STYLE = {
    "columnHeaders": [{"fontColor": solid(VERDE_900), "backColor": solid(VERDE_100),
                       "fontFamily": TITULAR, "fontSize": 9, "bold": True, "wordWrap": True}],
    "values": [{"fontColorPrimary": solid(TINTA), "backColorPrimary": solid(BLANCO),
                "fontColorSecondary": solid(TINTA), "backColorSecondary": solid(BLANCO),
                "fontFamily": TEXTO, "fontSize": 10}],
    "grid": [{"gridHorizontal": True, "gridHorizontalColor": solid(LINEA), "gridVertical": False,
              "outlineColor": solid(LINEA), "rowPadding": 4}],
    "total": [{"fontColor": solid(VERDE_900), "backColor": solid(VERDE_100), "fontFamily": TITULAR}],
}
AXES = {
    "categoryAxis": [{"labelColor": solid(TINTA), "fontFamily": TEXTO, "fontSize": 9,
                      "showAxisTitle": False, "gridlineShow": False}],
    "valueAxis": [{"labelColor": solid(TINTA), "fontFamily": TEXTO, "fontSize": 9,
                   "showAxisTitle": False, "gridlineColor": solid(LINEA), "gridlineStyle": "dotted"}],
    "legend": [{"show": True, "position": "Top", "labelColor": solid(TINTA), "fontFamily": TEXTO,
                "fontSize": 9}],
    "labels": [{"color": solid(TINTA), "fontFamily": TEXTO, "fontSize": 9}],
}

THEME = {
    "name": "Ayuda Excel",
    "dataColors": [VERDE_900, MOSTAZA, VERDE_500, ROJIZO, "#7FB8A4", TINTA, "#B07A1C", VERDE_700],
    "background": BLANCO,
    "foreground": TINTA,
    "tableAccent": VERDE_900,
    "good": VERDE_500,
    "neutral": MOSTAZA,
    "bad": ROJIZO,
    "maximum": VERDE_900,
    "center": MOSTAZA,
    "minimum": ROJIZO,
    "textClasses": {
        "callout": {"fontSize": 24, "fontFace": TITULAR, "color": VERDE_900},
        "title": {"fontSize": 11, "fontFace": TITULAR, "color": VERDE_900},
        "header": {"fontSize": 11, "fontFace": TITULAR, "color": VERDE_900},
        "label": {"fontSize": 10, "fontFace": TEXTO, "color": TINTA},
    },
    "visualStyles": {
        "*": {"*": CONTAINER},
        "page": {"*": {
            "background": [{"color": solid(CREMA), "transparency": 0}],
            "outspace": [{"color": solid(CREMA), "transparency": 0}],
        }},
        "textbox": {"*": NO_CONTAINER},
        "image": {"*": NO_CONTAINER},
        "card": {"*": {
            "labels": [{"color": solid(VERDE_900), "fontFamily": TITULAR, "fontSize": 24, "bold": True}],
            "categoryLabels": [{"color": solid(TINTA), "fontFamily": TEXTO, "fontSize": 10}],
            "title": [{"show": False}],
            "border": [{"show": True, "color": solid(LINEA), "radius": 12}],
            "accentBar": [{"show": True, "color": solid(MOSTAZA), "position": "Left", "width": 5}],
        }},
        "slicer": {"*": {
            "title": [{"show": False}],
            "header": [{"show": True, "fontColor": solid(VERDE_500), "fontFamily": TITULAR,
                        "textSize": 9, "bold": True}],
            "items": [{"fontColor": solid(TINTA), "fontFamily": TEXTO, "textSize": 10}],
            "date": [{"fontColor": solid(TINTA), "fontFamily": TEXTO, "textSize": 10}],
            "slider": [{"color": solid(VERDE_900)}],
        }},
        "tableEx": {"*": TABLE_STYLE},
        "pivotTable": {"*": {**TABLE_STYLE,
                             "rowHeaders": [{"fontColor": solid(TINTA), "fontFamily": TEXTO,
                                             "fontSize": 10}]}},
        "lineChart": {"*": {**AXES, "lineStyles": [{"strokeWidth": 3}]}},
        "clusteredColumnChart": {"*": AXES},
        "clusteredBarChart": {"*": AXES},
        "donutChart": {"*": {
            "legend": [{"show": True, "position": "Bottom", "labelColor": solid(TINTA),
                        "fontFamily": TEXTO, "fontSize": 9}],
            "labels": [{"color": solid(TINTA), "fontFamily": TEXTO, "fontSize": 9}],
        }},
    },
}

BASE_THEME = {"name": "CY24SU10", "dataColors": THEME["dataColors"]}


def write_report(base: Path) -> None:
    report = base / f"{NAME}.Report"
    definition = report / "definition"
    for path in (definition, report / "StaticResources"):
        clear(path)
    (definition / "pages").mkdir(parents=True, exist_ok=True)
    write_json(report / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}},
    })
    write_json(definition / "version.json", {
        "$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    write_json(definition / "report.json", {
        "$schema": f"{SCHEMA}/report/1.0.0/schema.json",
        "themeCollection": {
            "baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.59", "type": "SharedResources"},
            "customTheme": {"name": THEME_FILE, "reportVersionAtImport": "5.59",
                            "type": "RegisteredResources"},
        },
        "layoutOptimization": "None",
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources", "items": [
                {"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources", "items": [
                {"name": THEME_FILE, "path": THEME_FILE, "type": "CustomTheme"},
                {"name": LOGO_FILE, "path": LOGO_FILE, "type": "Image"}]},
        ],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True},
    })
    static = report / "StaticResources"
    write_json(static / "SharedResources" / "BaseThemes" / "CY24SU10.json", BASE_THEME)
    write_json(static / "RegisteredResources" / THEME_FILE, THEME)
    shutil.copyfile(ROOT / "assets" / LOGO_FILE, static / "RegisteredResources" / LOGO_FILE)

    pages = build_pages()
    write_json(definition / "pages" / "pages.json", {
        "$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.key for p in pages], "activePageName": pages[0].key})
    for p in pages:
        folder = definition / "pages" / p.key
        write_json(folder / "page.json", {
            "$schema": f"{SCHEMA}/page/1.0.0/schema.json", "name": p.key,
            "displayName": p.display, "displayOption": "FitToPage", "height": H, "width": W})
        for v in p.visuals:
            write_json(folder / "visuals" / v["name"] / "visual.json", v)


def clear(path: Path) -> None:
    """Borra los ficheros de una carpeta. Las carpetas vacías que no se puedan borrar
    (Power BI Desktop las tiene abiertas) se dejan: luego se reutilizan."""
    if not path.exists():
        return
    for item in sorted(path.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        try:
            item.unlink() if item.is_file() else item.rmdir()
        except OSError:
            pass


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    """Regenera el modelo y el informe. Conserva las carpetas .pbi (caché de Desktop)."""
    OUT.mkdir(exist_ok=True)
    write_json(OUT / f"{NAME}.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0",
        "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True},
    })
    model_def = OUT / f"{NAME}.SemanticModel" / "definition"
    clear(model_def)
    write_model(OUT)
    write_report(OUT)
    (OUT / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")
    print(f"Proyecto generado en {OUT}")


if __name__ == "__main__":
    main()
