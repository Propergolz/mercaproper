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

M_CESTAS = """
let
    Origen = LeerCsv("cestas.csv", {{"peso", type number}, {"cantidad", type number}})
in
    Origen
"""

M_CESTA = """
let
    Origen = LeerCsv("cesta_diaria.csv", {
        {"fecha", type date}, {"precio_unidad", type number}, {"coste", type number}})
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
    "Cestas": (M_CESTAS, [
        ("clave", S, None, {}), ("Cesta", S, None, {"src": "cesta"}),
        ("Partida", S, None, {"src": "grupo"}), ("Peso en el IPC", D, PCT, {"src": "peso"}),
        ("id_producto", S, None, {}), ("Producto de la cesta", S, None, {"src": "producto"}),
        ("Cantidad", D, "0.###", {"src": "cantidad"}), ("Unidad", S, None, {"src": "unidad"}),
    ]),
    "CestaDiaria": (M_CESTA, [
        ("clave", S, None, {}), ("fecha", DT, DATE, {}),
        ("precio_unidad", D, EUR, {}), ("coste", D, EUR, {}),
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


# La cesta elegida en el selector; si no se elige ninguna, la del INE.
CESTA_ELEGIDA = 'CALCULATE ( SELECTEDVALUE ( Cestas[Cesta], "IPC (INE)" ), ALLSELECTED ( Cestas ) )'

CESTA_AHORA = """
VAR C = [Cesta elegida]
VAR F = MAX ( CestaDiaria[fecha] )
RETURN CALCULATE ( SUM ( CestaDiaria[coste] ), KEEPFILTERS ( Cestas[Cesta] = C ), CestaDiaria[fecha] = F )
"""

CESTA_INICIO = """
VAR C = [Cesta elegida]
VAR F = CALCULATE ( MIN ( CestaDiaria[fecha] ), ALLSELECTED ( Calendario ) )
RETURN CALCULATE ( SUM ( CestaDiaria[coste] ), KEEPFILTERS ( Cestas[Cesta] = C ),
    REMOVEFILTERS ( Calendario ), CestaDiaria[fecha] = F )
"""

# Para comparar las dos cestas en un mismo gráfico (una línea por cesta)
CESTA_INDICE = """
VAR F = MAX ( CestaDiaria[fecha] )
VAR F0 = CALCULATE ( MIN ( CestaDiaria[fecha] ), ALLSELECTED ( Calendario ) )
VAR Ahora = CALCULATE ( SUM ( CestaDiaria[coste] ), CestaDiaria[fecha] = F )
VAR Inicio = CALCULATE ( SUM ( CestaDiaria[coste] ), REMOVEFILTERS ( Calendario ), CestaDiaria[fecha] = F0 )
RETURN IF ( Inicio > 0, 100 * Ahora / Inicio )
"""

# (nombre, DAX, formato, carpeta). Nombres pensados para quien no es experto: son los
# que se leen en tarjetas, leyendas y cabeceras de tabla.
MEASURES = [
    ("Fecha base", "CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )", DATE, "Técnicas"),
    ("Fecha final", "MAX ( PreciosDiarios[fecha] )", DATE, "Técnicas"),
    ("Precio", "AVERAGE ( PreciosDiarios[precio] )", EUR, "Productos"),
    ("Precio del producto elegido", "IF ( HASONEVALUE ( Productos[Producto] ), [Precio] )", EUR, "Productos"),
    ("Producto seleccionado", 'SELECTEDVALUE ( Productos[Producto], "Varios productos" )', None, "Productos"),
    ("Formato seleccionado", 'SELECTEDVALUE ( Productos[Formato] )', None, "Productos"),
    ("Nivel de precios", index_measure("precio_comparable"), "0.0", "Precios"),
    ("Nivel de precios por kg-l", index_measure("precio_referencia"), "0.0", "Técnicas"),
    ("Subida de precios", "VAR I = [Nivel de precios] RETURN IF ( NOT ISBLANK ( I ), I / 100 - 1 )", PCT, "Precios"),
    ("Precio al inicio", """
VAR F = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )
RETURN CALCULATE ( AVERAGE ( PreciosDiarios[precio] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = F )
""", EUR, "Productos"),
    ("Precio ahora", """
VAR F = MAX ( PreciosDiarios[fecha] )
RETURN CALCULATE ( AVERAGE ( PreciosDiarios[precio] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = F )
""", EUR, "Productos"),
    ("Variación del precio", """
VAR FI = CALCULATE ( MIN ( PreciosDiarios[fecha] ), ALLSELECTED ( Calendario ) )
VAR FF = MAX ( PreciosDiarios[fecha] )
VAR PrecioIni = CALCULATE ( AVERAGE ( PreciosDiarios[precio_comparable] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = FI )
VAR PrecioFin = CALCULATE ( AVERAGE ( PreciosDiarios[precio_comparable] ), REMOVEFILTERS ( Calendario ), PreciosDiarios[fecha] = FF )
RETURN IF ( PrecioIni > 0 && PrecioFin > 0, PrecioFin / PrecioIni - 1 )
""", PCT, "Productos"),
    ("Productos a la venta", "DISTINCTCOUNT ( PreciosDiarios[id_producto] )", "#,0", "Catálogo"),
    ("Productos nuevos", "CALCULATE ( COUNTROWS ( Catalogo ), Catalogo[alta_inicial] = FALSE () )", "#,0", "Catálogo"),
    ("Productos retirados", "CALCULATE ( COUNTROWS ( Catalogo ), USERELATIONSHIP ( Catalogo[fecha_baja], Calendario[Fecha] ) )", "#,0", "Catálogo"),
    ("Cambios de precio", f"CALCULATE ( COUNTROWS ( Cambios ), {NO_CAMBIO} )", "#,0", "Cambios"),
    ("Subidas", 'CALCULATE ( COUNTROWS ( Cambios ), Cambios[tipo] = "subida" )', "#,0", "Cambios"),
    ("Bajadas", 'CALCULATE ( COUNTROWS ( Cambios ), Cambios[tipo] = "bajada" )', "#,0", "Cambios"),
    ("% de subidas", "DIVIDE ( [Subidas], [Subidas] + [Bajadas] )", PCT, "Cambios"),
    ("Cambios por producto", "DIVIDE ( [Cambios de precio], [Productos a la venta] )", "0.00", "Cambios"),
    ("Días sin cambiar de precio", f"CALCULATE ( AVERAGE ( Cambios[dias_precio_anterior] ), {NO_CAMBIO} )", "0", "Cambios"),
    ("Casos de reduflación", "CALCULATE ( COUNTROWS ( Cambios ), Cambios[reduflacion] = TRUE () )", "#,0", "Cambios"),
    ("Cesta elegida", CESTA_ELEGIDA, None, "Cesta"),
    ("Cesta ahora", CESTA_AHORA, EUR, "Cesta"),
    ("Evolución de la cesta (100 = primer día)", CESTA_INDICE, "0.0", "Cesta"),
    ("Cesta al inicio", CESTA_INICIO, EUR, "Cesta"),
    ("Variación de la cesta", "VAR A = [Cesta ahora] VAR B = [Cesta al inicio] RETURN IF ( B > 0, A / B - 1 )", PCT, "Cesta"),
    ("IPC de alimentos (INE)", ipc_measure("Nacional"), "0.0", "IPC"),
]

RELATIONSHIPS = [
    ("PreciosDiarios", "id_producto", "Productos", "id_producto", True),
    ("PreciosDiarios", "fecha", "Calendario", "Fecha", True),
    ("Cambios", "id_producto", "Productos", "id_producto", True),
    ("Cambios", "Fecha del cambio", "Calendario", "Fecha", True),
    ("Catalogo", "id_producto", "Productos", "id_producto", True),
    ("Catalogo", "fecha_alta", "Calendario", "Fecha", True),
    ("Catalogo", "fecha_baja", "Calendario", "Fecha", False),
    ("CestaDiaria", "fecha", "Calendario", "Fecha", True),
    ("CestaDiaria", "clave", "Cestas", "clave", True),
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
        if fmt:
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
LINEA, ROJIZO, GRIS = "#DFE5E1", "#C4532D", "#5B6B64"
TITULAR, TEXTO = "Montserrat", "Lato"

LOGO_BLANCO = "logo-ayuda-excel-blanco.png"
THEME_FILE = "AyudaExcel.json"
TOOLTIP_PAGE = "tooltipprecio"

# Enlaces del pie de la barra lateral: (texto, URL, color del texto, sufijo del visual)
LINKS = [
    ("ayudaexcel.com", "https://ayudaexcel.com", "#F0B44C", "EnlaceWeb"),
    ("LinkedIn  ›", "https://www.linkedin.com/in/sergiopropergol", "#E5EFE9", "EnlaceLinkedin"),
    ("YouTube  ›", "https://www.youtube.com/@SergioPropergol", "#E5EFE9", "EnlaceYoutube"),
]

# Rejilla: barra lateral de 200 px; contenido con márgenes de 16/24 px
RAIL = 200
X0 = RAIL + 16
CW = W - 24 - X0          # 1040
G = 16
Y0, Y1 = 112, 664
CH = Y1 - Y0

# Anchos de columna que Sergio ajustó a mano en Desktop (se conservan)
ANCHO_PRODUCTO_RANKINGS = 308.24
ANCHO_PRODUCTO_EVOLUCION = 265.71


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


def color(hex_color: str) -> dict:
    return {"solid": {"color": lit(f"'{hex_color}'")}}


def split(n: int, total: int = CW, gap: int = G) -> int:
    return (total - gap * (n - 1)) // n


def off(*names: str) -> dict:
    return {n: [{"properties": {"show": lit("false")}}] for n in names}


PLAIN = off("background", "border", "title", "dropShadow", "visualHeader")


def slicer_objects(mode: str, search: bool = False) -> dict:
    objects = {"data": [{"properties": {"mode": lit(f"'{mode}'")}}]}
    if search:
        objects["general"] = [{"properties": {"selfFilterEnabled": lit("true")}}]
    return objects


def table_objects(image_height: int | None = None, product_width: float | None = None) -> dict:
    objects: dict = {}
    if image_height:
        objects["grid"] = [{"properties": {"imageHeight": lit(f"{image_height}D")}}]
    if product_width:
        objects["columnWidth"] = [{"properties": {"value": lit(f"{product_width}D")},
                                   "selector": {"metadata": "Productos.Producto"}}]
    return objects


def paragraphs(*runs: tuple[str, str, str, bool, str]) -> list:
    """Cada run: (texto, fuente, tamaño, negrita, color). Un párrafo por run."""
    out = []
    for value, font, size, bold, hex_color in runs:
        style = {"fontFamily": font, "fontSize": size, "color": hex_color}
        if bold:
            style["fontWeight"] = "bold"
        out.append({"textRuns": [{"value": value, "textStyle": style}]})
    return out


class Page:
    def __init__(self, key: str, display: str, title: str, subtitle: str = "",
                 slicers: tuple[str, ...] = ("fecha", "categoria"), kind: str = "normal",
                 width: int = W, height: int = H) -> None:
        self.key, self.display, self.title = key, display, title
        self.kind, self.width, self.height = kind, width, height
        self.visuals: list[dict] = []
        self.bookmarks: list[dict] = []
        if kind == "normal":
            right = self._slicers(slicers)
            self.textbox(X0, 14, right - X0 - 16, 92, paragraphs(
                ("MERCADONA", TITULAR, "9pt", True, VERDE_500),
                (title, TITULAR, "18pt", True, VERDE_900),
                (subtitle, TEXTO, "10pt", False, TINTA),
            ))

    # -- piezas fijas -------------------------------------------------------
    def _slicers(self, which: tuple[str, ...]) -> int:
        spec = {
            "fecha": (266, col("Calendario", "Fecha"), "Between"),
            "categoria": (180, col("Productos", "Categoría"), "Dropdown"),
            "marca": (160, col("Productos", "Tipo de marca"), "Dropdown"),
            "cesta": (180, col("Cestas", "Cesta"), "Dropdown"),
        }
        x = W - 24
        for key in reversed(("fecha", "categoria", "marca", "cesta")):
            if key in which:
                width, field, mode = spec[key]
                x -= width
                objects = slicer_objects(mode)
                if key == "cesta":
                    objects["selection"] = [{"properties": {"singleSelect": lit("true")}}]
                self.add("slicer", x, 22, width, 64, {"Values": [field]}, objects=objects)
                x -= 12
        return x + 12

    def navigation(self, pages: list["Page"], number: int) -> None:
        self._raw(0, 0, RAIL, H, {"visualType": "shape", "objects": {
            "shape": [{"properties": {"tileShape": lit("'rectangle'")}}],
            "fill": [{"properties": {"show": lit("true")}},
                     {"properties": {"fillColor": color(VERDE_900), "transparency": lit("0D")},
                      "selector": {"id": "default"}}],
            "outline": [{"properties": {"show": lit("false")}}],
        }, "visualContainerObjects": PLAIN}, z=1)
        self._raw(20, 20, 160, 63, {"visualType": "image", "objects": {
            "general": [{"properties": {"imageUrl": {"expr": {"ResourcePackageItem": {
                "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": LOGO_BLANCO}}}}}],
            "imageScaling": [{"properties": {"imageScalingType": lit("'Fit'")}}],
        }, "visualContainerObjects": PLAIN}, z=2)
        y = 120
        for p in pages:
            self._button(p, current=(p.key == self.key), y=y)
            y += 44
        self.rail_links()
        self.textbox(W - 24 - 420, 676, 420, 28, [{"horizontalTextAlignment": "right", "textRuns": [
            {"value": "Datos: tienda.mercadona.es e INE  ·  ", "textStyle": {
                "fontFamily": TEXTO, "fontSize": "8pt", "color": GRIS}},
            {"value": f"{number:02d}", "textStyle": {
                "fontFamily": TITULAR, "fontSize": "9pt", "fontWeight": "bold", "color": VERDE_900}},
        ]}])

    def rail_links(self) -> None:
        """Enlaces al pie de la barra: web, LinkedIn y YouTube."""
        for i, (label, url, font, name) in enumerate(LINKS):
            self._raw(12, 596 + i * 34, RAIL - 24, 30, {
                "visualType": "actionButton",
                "objects": {
                    "icon": [{"properties": {"shapeType": lit("'blank'")}, "selector": {"id": "default"}},
                             {"properties": {"show": lit("false"), "placement": lit("'left'")}}],
                    "shape": [{"properties": {"tileShape": lit("'rectangleRounded'"),
                                              "roundEdge": lit("15L")}},
                              {"properties": {"tileShape": lit("'rectangleRounded'")},
                               "selector": {"id": "default"}}],
                    "outline": [{"properties": {"show": lit("false")}}],
                    "fill": [
                        {"properties": {"show": lit("true")}},
                        {"properties": {"fillColor": color(VERDE_900), "transparency": lit("0D")},
                         "selector": {"id": "default"}},
                        {"properties": {"fillColor": color(VERDE_700), "transparency": lit("0D")},
                         "selector": {"id": "hover"}},
                    ],
                    "text": [
                        {"properties": {"show": lit("true")}},
                        {"properties": {
                            "text": text(label), "fontColor": color(font), "fontSize": lit("9D"),
                            "fontFamily": lit("'Montserrat'"), "bold": lit("true"),
                            "horizontalAlignment": lit("'left'"), "leftMargin": lit("12D"),
                        }, "selector": {"id": "default"}},
                    ],
                },
                "visualContainerObjects": {**PLAIN, "visualLink": [{"properties": {
                    "show": lit("true"), "type": lit("'WebUrl'"), "webUrl": text(url)}}]},
            }, name=f"{self.key}{name}", z=200 + i)

    def _button(self, target: "Page", current: bool, y: int) -> None:
        fill = VERDE_500 if current else VERDE_900
        font = BLANCO if current else VERDE_100
        self._raw(12, y, RAIL - 24, 38, {
            "visualType": "actionButton",
            "objects": {
                "icon": [{"properties": {"shapeType": lit("'blank'")}, "selector": {"id": "default"}},
                         {"properties": {"show": lit("false"), "placement": lit("'left'")}}],
                "shape": [{"properties": {"tileShape": lit("'rectangleRounded'"),
                                          "roundEdge": lit("15L")}},
                          {"properties": {"tileShape": lit("'rectangleRounded'")},
                           "selector": {"id": "default"}}],
                "outline": [{"properties": {"show": lit("false")}}],
                "fill": [
                    {"properties": {"show": lit("true")}},
                    {"properties": {"fillColor": color(fill), "transparency": lit("0D")},
                     "selector": {"id": "default"}},
                    {"properties": {"fillColor": color(VERDE_700), "transparency": lit("0D")},
                     "selector": {"id": "hover"}},
                ],
                "text": [
                    {"properties": {"show": lit("true")}},
                    {"properties": {
                        "text": text(target.display), "fontColor": color(font),
                        "fontSize": lit("10D"), "fontFamily": lit("'Montserrat'"),
                        "bold": lit("true" if current else "false"),
                        "horizontalAlignment": lit("'left'"), "leftMargin": lit("12D"),
                    }, "selector": {"id": "default"}},
                    {"properties": {"fontColor": color(BLANCO)}, "selector": {"id": "hover"}},
                ],
            },
            "visualContainerObjects": {**PLAIN, "visualLink": [{"properties": {
                "show": lit("true"), "type": lit("'PageNavigation'"),
                "navigationSection": lit(f"'{target.key}'"),
            }}]},
        }, z=100)

    # -- visuales -----------------------------------------------------------
    def textbox(self, x: int, y: int, w: int, h: int, paras: list, *, name: str | None = None,
                hidden: bool = False, z: int | None = None) -> None:
        self._raw(x, y, w, h, {"visualType": "textbox",
                               "objects": {"general": [{"properties": {"paragraphs": paras}}]},
                               "visualContainerObjects": PLAIN}, name=name, hidden=hidden, z=z)

    def add(self, vtype: str, x: int, y: int, w: int, h: int, buckets: dict, *,
            title: str | None = None, sort: tuple[dict, str] | None = None,
            filters: list | None = None, objects: dict | None = None,
            tooltip_page: str | None = None) -> None:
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
        vco: dict = {}
        if title:
            vco["title"] = [{"properties": {"show": lit("true"), "text": text(title)}}]
        if tooltip_page:
            vco["visualTooltip"] = [{"properties": {
                "show": lit("true"), "type": lit("'ReportPage'"), "section": lit(f"'{tooltip_page}'")}}]
        if vco:
            visual["visualContainerObjects"] = vco
        self._raw(x, y, w, h, visual, filters=filters)

    def cards(self, measures: list[str], y: int = Y0, h: int = 92, total: int = CW) -> None:
        w = split(len(measures), total)
        for i, m in enumerate(measures):
            self.add("card", X0 + i * (w + G), y, w, h, {"Values": [mea(m)]})

    def _raw(self, x: float, y: float, w: float, h: float, visual: dict,
             filters: list | None = None, z: int | None = None, name: str | None = None,
             hidden: bool = False) -> None:
        n = len(self.visuals)
        container = {
            "$schema": f"{SCHEMA}/visualContainer/1.0.0/schema.json",
            "name": name or f"{self.key}v{n:02d}",
            "position": {"x": x, "y": y, "z": (z if z is not None else 1000 + n * 10) + n,
                         "width": w, "height": h, "tabOrder": n},
            "visual": visual,
        }
        if filters:
            container["filterConfig"] = {"filters": filters}
        if hidden:
            container["isHidden"] = True
        self.visuals.append(container)

    # -- botones y panel desplegable -------------------------------------------
    def button(self, x: int, y: int, w: int, h: int, label: str, link: dict, *, fill: str,
               font: str, hover: str, name: str | None = None, hidden: bool = False,
               z: int | None = None) -> None:
        """Botón con texto, esquinas suaves y una acción (marcador o página)."""
        self._raw(x, y, w, h, {
            "visualType": "actionButton",
            "objects": {
                "icon": [{"properties": {"shapeType": lit("'blank'")}, "selector": {"id": "default"}},
                         {"properties": {"show": lit("false"), "placement": lit("'left'")}}],
                "shape": [{"properties": {"tileShape": lit("'rectangleRounded'"),
                                          "roundEdge": lit("3L")}},
                          {"properties": {"tileShape": lit("'rectangleRounded'")},
                           "selector": {"id": "default"}}],
                "outline": [{"properties": {"show": lit("false")}}],
                "fill": [
                    {"properties": {"show": lit("true")}},
                    {"properties": {"fillColor": color(fill), "transparency": lit("0D")},
                     "selector": {"id": "default"}},
                    {"properties": {"fillColor": color(hover), "transparency": lit("0D")},
                     "selector": {"id": "hover"}},
                ],
                "text": [
                    {"properties": {"show": lit("true")}},
                    {"properties": {
                        "text": text(label), "fontColor": color(font), "fontSize": lit("10D"),
                        "fontFamily": lit("'Montserrat'"), "bold": lit("true"),
                        "horizontalAlignment": lit("'center'"),
                    }, "selector": {"id": "default"}},
                ],
            },
            "visualContainerObjects": {**PLAIN, "visualLink": [{"properties": link}]},
        }, name=name, hidden=hidden, z=z)

    def info_panel(self, key: str, x: int, y: int, w: int, h: int, opener: tuple[int, int, int, int],
                   opener_label: str, title: str, columns: list[tuple[str, list[tuple[str, str]]]],
                   idea: str) -> None:
        """Panel oculto que se despliega con un botón y se cierra con otro (dos marcadores)."""
        on, off = f"{key}Mostrar", f"{key}Ocultar"
        names: list[str] = []

        def nm(suffix: str) -> str:
            names.append(f"{key}{suffix}")
            return names[-1]

        z0 = 50000
        self._raw(x, y, w, h, {"visualType": "shape", "objects": {
            "shape": [{"properties": {"tileShape": lit("'rectangle'")}}],
            "fill": [{"properties": {"show": lit("true")}},
                     {"properties": {"fillColor": color(BLANCO), "transparency": lit("0D")},
                      "selector": {"id": "default"}}],
            "outline": [{"properties": {"show": lit("true"), "lineColor": color(VERDE_900),
                                        "weight": lit("2D")}}],
        }, "visualContainerObjects": PLAIN}, name=nm("Fondo"), hidden=True, z=z0)
        self.textbox(x + 24, y + 16, w - 200, 40, paragraphs(
            (title, TITULAR, "16pt", True, VERDE_900)), name=nm("Titulo"), hidden=True, z=z0 + 1)
        self.button(x + w - 140, y + 18, 116, 34, "Cerrar  ✕", {
            "show": lit("true"), "type": lit("'Bookmark'"), "bookmark": lit(f"'{off}'")},
            fill=VERDE_900, font=BLANCO, hover=VERDE_700, name=nm("Cerrar"), hidden=True, z=z0 + 2)
        col_w = (w - 24 * 2 - 32) // len(columns)
        body_h = h - 16 - 56 - 96
        for i, (heading, items) in enumerate(columns):
            paras = [{"textRuns": [{"value": heading, "textStyle": {
                "fontFamily": TITULAR, "fontSize": "10pt", "fontWeight": "bold", "color": VERDE_500}}]}]
            for label, value in items:
                paras.append({"textRuns": [
                    {"value": f"{label}: ", "textStyle": {"fontFamily": TEXTO, "fontSize": "10pt",
                                                          "fontWeight": "bold", "color": VERDE_900}},
                    {"value": value, "textStyle": {"fontFamily": TEXTO, "fontSize": "10pt",
                                                   "color": TINTA}},
                ]})
            self.textbox(x + 24 + i * (col_w + 32), y + 64, col_w, body_h, paras,
                         name=nm(f"Col{i}"), hidden=True, z=z0 + 3 + i)
        iy = y + h - 88
        self._raw(x + 24, iy, w - 48, 72, {"visualType": "shape", "objects": {
            "shape": [{"properties": {"tileShape": lit("'rectangle'")}}],
            "fill": [{"properties": {"show": lit("true")}},
                     {"properties": {"fillColor": color(VERDE_900), "transparency": lit("0D")},
                      "selector": {"id": "default"}}],
            "outline": [{"properties": {"show": lit("false")}}],
        }, "visualContainerObjects": PLAIN}, name=nm("IdeaFondo"), hidden=True, z=z0 + 10)
        self.textbox(x + 44, iy + 10, w - 88, 56, paragraphs(
            ("QUÉDATE CON ESTA IDEA", TITULAR, "8pt", True, MOSTAZA),
            (idea, TITULAR, "11pt", True, BLANCO)), name=nm("Idea"), hidden=True, z=z0 + 11)

        ox, oy, ow, oh = opener
        self.button(ox, oy, ow, oh, opener_label, {
            "show": lit("true"), "type": lit("'Bookmark'"), "bookmark": lit(f"'{on}'")},
            fill=VERDE_100, font=VERDE_900, hover=LINEA, z=z0 - 2)
        # Mismo botón encima, en verde oscuro, visible solo con el panel abierto: al pulsarlo
        # otra vez se cierra (Power BI no tiene botones de alternar).
        self.button(ox, oy, ow, oh, opener_label, {
            "show": lit("true"), "type": lit("'Bookmark'"), "bookmark": lit(f"'{off}'")},
            fill=VERDE_900, font=BLANCO, hover=VERDE_700, name=nm("BotonActivo"), hidden=True,
            z=z0 - 1)

        types = {v["name"]: v["visual"]["visualType"] for v in self.visuals if v["name"] in names}
        for bm, display_name, hide in ((on, opener_label, False), (off, "Cerrar " + title, True)):
            containers = {}
            for n in names:
                single = {"visualType": types[n], "objects": {}}
                if hide:
                    single["display"] = {"mode": "hidden"}
                containers[n] = {"singleVisual": single}
            self.bookmarks.append({
                "$schema": f"{SCHEMA}/bookmark/1.0.0/schema.json",
                "displayName": display_name,
                "name": bm,
                "options": {"targetVisualNames": names, "applyOnlyToTargetVisuals": True,
                            "suppressData": True, "suppressActiveSection": True},
                "explorationState": {"version": "1.3", "activeSection": self.key,
                                     "sections": {self.key: {"visualContainers": containers}}},
            })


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
    categoria = col("Productos", "Categoría")
    marca_tipo = col("Productos", "Tipo de marca")
    half = split(2)
    pages: list[Page] = []

    def page(*args, **kwargs) -> Page:
        p = Page(*args, **kwargs)
        pages.append(p)
        return p

    p = page("resumen", "Resumen", "¿Cuánto han subido los precios?",
             "100 = precios del primer día. Si la línea sube, Mercadona está más cara.")
    p.cards(["Subida de precios", "Productos a la venta", "Cambios de precio", "Subidas", "Bajadas"])
    p.add("lineChart", X0, Y0 + 108, CW, CH - 108,
          {"Category": [fecha], "Y": [mea("Nivel de precios")]},
          title="Nivel de precios (100 = primer día)")

    p = page("categorias", "Categorías", "¿Qué categorías suben más?",
             "Cuánto ha subido cada categoría en el periodo elegido.")
    p.add("clusteredBarChart", X0, Y0, half, CH, {"Category": [categoria],
          "Y": [mea("Subida de precios")]}, title="Subida por categoría",
          sort=(mea("Subida de precios"), "Descending"))
    p.add("pivotTable", X0 + half + G, Y0, half, CH, {
        "Rows": [categoria, col("Productos", "Subcategoría")],
        "Values": [mea("Subida de precios"), mea("Productos a la venta")],
    }, title="Detalle por subcategoría")

    p = page("productos", "Rankings", "Lo que más sube y lo que más baja",
             "Haz clic en un producto para ver abajo cómo ha cambiado su precio.")
    p.add("tableEx", X0, Y0, CW, 330, {"Values": [
        col("Productos", "Imagen"), col("Productos", "Producto"), col("Productos", "Marca"),
        col("Productos", "Formato"), mea("Precio al inicio"), mea("Precio ahora"),
        mea("Variación del precio")]},
        sort=(mea("Variación del precio"), "Descending"),
        objects=table_objects(40, ANCHO_PRODUCTO_RANKINGS), tooltip_page=TOOLTIP_PAGE)
    p.add("lineChart", X0, Y0 + 346, CW, CH - 346, {"Category": [fecha],
          "Y": [mea("Precio del producto elegido")]},
          title="Evolución del precio del producto elegido (haz clic en la tabla)")

    p = page("evolucion", "Evolución por producto", "Busca un producto",
             "Elige categoría, subcategoría o escribe el nombre del producto.", slicers=("fecha",))
    left = 260
    p.add("slicer", X0, Y0, left, 64, {"Values": [categoria]}, objects=slicer_objects("Dropdown"))
    p.add("slicer", X0, Y0 + 76, left, 64, {"Values": [col("Productos", "Subcategoría")]},
          objects=slicer_objects("Dropdown"))
    p.add("slicer", X0, Y0 + 152, left, CH - 152, {"Values": [col("Productos", "Producto")]},
          objects=slicer_objects("Basic", search=True))
    rx, rw = X0 + left + G, CW - left - G
    p.add("tableEx", rx, Y0, rw, 240, {"Values": [
        col("Productos", "Imagen"), col("Productos", "Producto"), col("Productos", "Formato"),
        mea("Precio al inicio"), mea("Precio ahora"), mea("Variación del precio")]},
        sort=(mea("Variación del precio"), "Descending"),
        objects=table_objects(56, ANCHO_PRODUCTO_EVOLUCION), title="Productos elegidos",
        tooltip_page=TOOLTIP_PAGE)
    p.add("lineChart", rx, Y0 + 256, rw, CH - 256, {"Category": [fecha],
          "Y": [mea("Precio")], "Series": [col("Productos", "Producto")]},
          title="Precio de cada producto (€)")

    p = page("cesta", "Cesta de la compra", "¿Cuánto cuesta la cesta de la compra?",
             "Elige la cesta arriba: la del IPC del INE o una al estilo de la OCU.",
             slicers=("fecha", "cesta"))
    p.cards(["Cesta elegida", "Cesta al inicio", "Cesta ahora", "Variación de la cesta"],
            total=CW - 232)
    p.add("lineChart", X0, Y0 + 108, half, CH - 108, {"Category": [fecha],
          "Y": [mea("Evolución de la cesta (100 = primer día)")], "Series": [col("Cestas", "Cesta")]},
          title="Las dos cestas (100 = primer día)")
    p.add("tableEx", X0 + half + G, Y0 + 108, half, CH - 108, {"Values": [
        col("Cestas", "Partida"), col("Cestas", "Producto de la cesta"),
        mea("Cesta al inicio"), mea("Cesta ahora"), mea("Variación de la cesta")]},
        sort=(mea("Variación de la cesta"), "Descending"), title="Producto a producto")
    p.info_panel(
        "infoCestas", X0 + 40, Y0 + 8, CW - 80, CH - 8,
        opener=(W - 24 - 216, Y0 + 26, 216, 40), opener_label="ⓘ  ¿En qué se diferencian?",
        title="¿En qué se diferencian las dos cestas?",
        columns=[
            ("CESTA IPC (INE)", [
                ("Qué mide", "cuánto cambia el gasto en el súper de un hogar medio."),
                ("Qué lleva", "87 productos: alimentación, bebidas, limpieza, papel, higiene "
                              "y mascotas."),
                ("Cuánto pesa cada uno", "lo mismo que ese gasto en el IPC oficial de 2026. "
                                         "La carne fresca pesa unas 20 veces más que el azúcar."),
                ("Cantidades", "proporciones sobre 100 € el primer día, no una compra real."),
                ("Responde a", "si compro como la familia media, ¿cuánto más pago?"),
            ]),
            ("CESTA ESTILO OCU", [
                ("Qué mide", "cuánto cuesta una compra básica concreta."),
                ("Qué lleva", "54 productos básicos, uno de cada tipo y siempre el más barato."),
                ("Cuánto pesa cada uno", "lo que cuesta su envase. El aceite cuenta lo que su "
                                         "botella y la sal, lo que su paquete."),
                ("Criterio", "el de la cesta económica de la OCU. Su lista no es pública, así "
                             "que es una aproximación."),
                ("Responde a", "si compro lo básico y lo más barato, ¿cuánto me cuesta?"),
            ]),
        ],
        idea="La del INE se parece a la inflación oficial. La de la OCU, a lo que notas en el ticket.",
    )
    p.textbox(X0, Y1 + 6, 830, 26, paragraphs(
        ("IPC (INE): pesos oficiales del gasto en supermercado, 100 € el primer día. Estilo OCU: "
         "un envase del producto más barato de cada tipo (la OCU no publica su lista).",
         TEXTO, "8pt", False, GRIS)))

    p = page("patrones", "Cuándo cambian", "¿Cuándo cambian los precios?",
             "Días con muchos cambios a la vez, día de la semana y categorías más movidas.")
    p.cards(["Cambios de precio", "Subidas", "Bajadas", "Días sin cambiar de precio"])
    p.add("clusteredColumnChart", X0, Y0 + 108, CW, 220, {"Category": [fecha],
          "Y": [mea("Subidas"), mea("Bajadas")]}, title="Cambios de precio cada día")
    yb = Y0 + 344
    p.add("clusteredColumnChart", X0, yb, half, Y1 - yb,
          {"Category": [col("Calendario", "Día semana")], "Y": [mea("Subidas"), mea("Bajadas")]},
          title="Por día de la semana")
    p.add("clusteredBarChart", X0 + half + G, yb, half, Y1 - yb, {"Category": [categoria],
          "Y": [mea("Cambios por producto")]}, title="Categorías que más cambian",
          sort=(mea("Cambios por producto"), "Descending"))

    p = page("marcas", "Marca propia", "Hacendado y compañía frente al resto",
             "Marca propia: Hacendado, Deliplus, Bosque Verde, Compy y Solcare.", slicers=("fecha",))
    wide = 680
    p.add("lineChart", X0, Y0, wide, CH, {"Category": [fecha], "Y": [mea("Nivel de precios")],
          "Series": [marca_tipo]}, title="Nivel de precios (100 = primer día)")
    p.add("clusteredBarChart", X0 + wide + G, Y0, CW - wide - G, CH, {"Category": [marca_tipo],
          "Y": [mea("Subida de precios")]}, title="Subida en el periodo")

    p = page("reduflacion", "Reduflación y rebajas", "Reduflación y rebajas",
             "Reduflación: el envase trae menos y el precio por kilo o litro sube.")
    p.add("tableEx", X0, Y0, CW, 260, {"Values": [
        col("Productos", "Imagen"), col("Productos", "Producto"), col("Cambios", "Fecha del cambio"),
        col("Cambios", "Cantidad antes"), col("Cambios", "Cantidad ahora"),
        col("Cambios", "Precio antes"), col("Cambios", "Precio ahora")]},
        title="Casos de reduflación", objects=table_objects(40),
        filters=[bool_filter("soloReduflacion", "Cambios", "reduflacion")])
    p.add("donutChart", X0, Y0 + 276, half, CH - 276, {"Category": [col("Cambios", "Resultado bajada")],
          "Y": [mea("Bajadas")]}, title="¿Qué pasa después de una bajada?")
    p.textbox(X0 + half + G, Y0 + 276, half, CH - 276, paragraphs(
        ("CÓMO LEERLO", TITULAR, "9pt", True, VERDE_500),
        ("Rebaja temporal", TITULAR, "12pt", True, VERDE_900),
        ("El precio baja y en menos de 30 días vuelve a subir.", TEXTO, "11pt", False, TINTA),
        ("Bajada consolidada", TITULAR, "12pt", True, VERDE_900),
        ("El precio baja y se mantiene más de 30 días.", TEXTO, "11pt", False, TINTA),
        ("En observación", TITULAR, "12pt", True, VERDE_900),
        ("Aún no han pasado 30 días desde la bajada.", TEXTO, "11pt", False, TINTA),
    ))

    p = page("catalogo", "Catálogo", "Productos que entran y salen",
             "Productos nuevos y retirados cada mes.")
    p.add("clusteredColumnChart", X0, Y0, half, CH, {"Category": [col("Calendario", "Mes")],
          "Y": [mea("Productos nuevos"), mea("Productos retirados")]}, title="Nuevos y retirados por mes")
    p.add("lineChart", X0 + half + G, Y0, half, CH, {"Category": [fecha],
          "Y": [mea("Productos a la venta")]}, title="Productos a la venta")

    p = page("ipc", "Mercadona frente al IPC", "¿Sube Mercadona más que el IPC?",
             "IPC de alimentos del INE. Las dos líneas empiezan en 100 el primer mes.",
             slicers=("fecha",))
    p.add("lineChart", X0, Y0, CW, CH, {"Category": [col("Calendario", "Mes")], "Y": [
        mea("Nivel de precios"), mea("IPC de alimentos (INE)")]},
        title="Mercadona frente al IPC de alimentos")

    for number, p in enumerate(pages, start=1):
        p.navigation(pages, number)

    # Tooltip: evolución del precio del producto sobre el que está el ratón
    t = Page(TOOLTIP_PAGE, "Tooltip precio", "", kind="tooltip", width=320, height=240)
    t.add("card", 0, 0, 320, 60, {"Values": [mea("Producto seleccionado")]})
    t.add("lineChart", 0, 60, 320, 180, {"Category": [fecha], "Y": [mea("Precio")]},
          title="Precio (€)")
    pages.append(t)
    return pages


def solid(hex_color: str) -> dict:
    return {"solid": {"color": hex_color}}


CONTAINER = {
    "background": [{"show": True, "color": solid(BLANCO), "transparency": 0}],
    "border": [{"show": True, "color": solid(LINEA), "radius": 12}],
    "dropShadow": [{"show": False}],
    "padding": [{"top": 10, "bottom": 10, "left": 14, "right": 14}],
    "title": [{"show": True, "fontColor": solid(VERDE_900), "fontFamily": TITULAR,
               "fontSize": 11, "bold": True, "alignment": "left"}],
}
PLAIN_STYLE = {
    "background": [{"show": False}], "border": [{"show": False}], "dropShadow": [{"show": False}],
    "title": [{"show": False}], "visualHeader": [{"show": False}],
    "padding": [{"top": 0, "bottom": 0, "left": 0, "right": 0}],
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
    "background": BLANCO, "foreground": TINTA, "tableAccent": VERDE_900,
    "good": VERDE_500, "neutral": MOSTAZA, "bad": ROJIZO,
    "maximum": VERDE_900, "center": MOSTAZA, "minimum": ROJIZO,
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
        "textbox": {"*": PLAIN_STYLE},
        "image": {"*": PLAIN_STYLE},
        "shape": {"*": PLAIN_STYLE},
        "actionButton": {"*": PLAIN_STYLE},
        "card": {"*": {
            "labels": [{"color": solid(VERDE_900), "fontFamily": TITULAR, "fontSize": 24, "bold": True}],
            "categoryLabels": [{"color": solid(TINTA), "fontFamily": TEXTO, "fontSize": 10}],
            "title": [{"show": False}],
        }},
        "slicer": {"*": {
            "title": [{"show": False}],
            "header": [{"show": True, "fontColor": solid(VERDE_500), "fontFamily": TITULAR,
                        "textSize": 9, "bold": True}],
            "items": [{"fontColor": solid(TINTA), "fontFamily": TEXTO, "textSize": 10}],
            "date": [{"fontColor": solid(TINTA), "fontFamily": TEXTO, "textSize": 10}],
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
                {"name": LOGO_BLANCO, "path": LOGO_BLANCO, "type": "Image"}]},
        ],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True},
    })
    static = report / "StaticResources"
    write_json(static / "SharedResources" / "BaseThemes" / "CY24SU10.json", BASE_THEME)
    write_json(static / "RegisteredResources" / THEME_FILE, THEME)
    shutil.copyfile(ROOT / "assets" / LOGO_BLANCO, static / "RegisteredResources" / LOGO_BLANCO)

    pages = build_pages()
    write_json(definition / "pages" / "pages.json", {
        "$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.key for p in pages], "activePageName": pages[0].key})
    bookmarks = [b for p in pages for b in p.bookmarks]
    if bookmarks:
        write_json(definition / "bookmarks" / "bookmarks.json", {
            "$schema": f"{SCHEMA}/bookmarksMetadata/1.0.0/schema.json",
            "items": [{"name": b["name"]} for b in bookmarks]})
        for b in bookmarks:
            write_json(definition / "bookmarks" / f"{b['name']}.bookmark.json", b)
    for p in pages:
        folder = definition / "pages" / p.key
        page_json = {"$schema": f"{SCHEMA}/page/2.0.0/schema.json", "name": p.key,
                     "displayName": p.display, "displayOption": "FitToPage",
                     "height": p.height, "width": p.width}
        if p.kind == "tooltip":
            # Microsoft: las páginas de tooltip necesitan un pageBinding con nombre único.
            page_json.update({"displayOption": "ActualSize", "type": "Tooltip",
                              "visibility": "HiddenInViewMode",
                              "pageBinding": {"name": tag("binding", p.key), "type": "Tooltip",
                                              "parameters": []}})
        write_json(folder / "page.json", page_json)
        for v in p.visuals:
            write_json(folder / "visuals" / v["name"] / "visual.json", v)


def clear(path: Path) -> None:
    """Borra los ficheros de una carpeta. Las carpetas que Windows no deje borrar (OneDrive o
    Power BI Desktop las tienen abiertas) se dejan vacías y se reutilizan."""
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
    clear(OUT / f"{NAME}.SemanticModel" / "definition")
    write_model(OUT)
    write_report(OUT)
    (OUT / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")
    print(f"Proyecto generado en {OUT}")


if __name__ == "__main__":
    main()
