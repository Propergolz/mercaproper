"""Almacén de precios basado en cambios.

Ficheros fuente (se actualizan cada día):
  data/capturas.csv   una fila por día capturado
  data/precios.csv    una fila por tramo de precio: el tramo dura mientras el producto
                      se ve todos los días con el mismo precio, cantidad y formato
  data/productos.csv  una fila por producto (atributos más recientes y marca)

Ficheros derivados (se recalculan enteros a partir de los anteriores):
  data/catalogo.csv   periodos en los que cada producto ha estado en el catálogo
  data/cambios.csv    un evento por cada cambio de precio o de cantidad
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"

STATE_COLUMNS = ["precio", "precio_referencia", "cantidad_unidad", "formato_cantidad", "disponible"]
PRECIOS_COLUMNS = ["id_producto", "fecha_desde", "fecha_hasta", *STATE_COLUMNS]
CAPTURAS_COLUMNS = ["fecha", "productos"]
PRODUCTOS_COLUMNS = [
    "id_producto",
    "producto",
    "marca",
    "marca_propia",
    "peso_variable",
    "formato_envase",
    "unidad_venta",
    "url_imagen",
    "id_categoria",
    "categoria",
    "id_subcategoria",
    "subcategoria",
    "primera_fecha",
    "ultima_fecha",
    "activo",
    "precio_actual",
    "precio_referencia_actual",
]

# Marcas propias de Mercadona.
MARCAS_PROPIAS = {"Hacendado", "Deliplus", "Bosque Verde", "Compy", "Solcare"}

# Días que se vigila una bajada para decidir si fue rebaja temporal o bajada consolidada.
DIAS_OBSERVACION_BAJADA = 30


# ---------------------------------------------------------------------------
# Lectura y escritura
# ---------------------------------------------------------------------------


def read_csv(name: str, columns: list[str]) -> pd.DataFrame:
    path = DATA / name
    if not path.exists():
        return pd.DataFrame(columns=columns)
    return pd.read_csv(path, dtype={"id_producto": str}, keep_default_na=True)


def write_csv(df: pd.DataFrame, name: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    df.to_csv(DATA / name, index=False, encoding="utf-8", lineterminator="\n")


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    precios = read_csv("precios.csv", PRECIOS_COLUMNS)
    capturas = read_csv("capturas.csv", CAPTURAS_COLUMNS)
    productos = read_csv("productos.csv", PRODUCTOS_COLUMNS)
    if not precios.empty:
        precios["disponible"] = precios["disponible"].astype(bool)
    return precios, capturas, productos


def save(precios: pd.DataFrame, capturas: pd.DataFrame, productos: pd.DataFrame) -> None:
    precios = precios.sort_values(["id_producto", "fecha_desde"], key=_id_sort_key)
    capturas = capturas.sort_values("fecha")
    write_csv(precios[PRECIOS_COLUMNS], "precios.csv")
    write_csv(capturas[CAPTURAS_COLUMNS], "capturas.csv")

    catalogo = derive_catalogo(precios, capturas)
    cambios = derive_cambios(precios)
    productos = finalize_productos(productos, precios, capturas)
    write_csv(productos[PRODUCTOS_COLUMNS], "productos.csv")
    write_csv(catalogo, "catalogo.csv")
    write_csv(cambios, "cambios.csv")
    write_csv(derive_cesta(precios, capturas), "cesta_diaria.csv")


def _id_sort_key(series: pd.Series) -> pd.Series:
    if series.name == "id_producto":
        return pd.to_numeric(series, errors="coerce").fillna(10**12)
    return series


# ---------------------------------------------------------------------------
# Aplicar la foto de un día
# ---------------------------------------------------------------------------


def apply_snapshot(
    precios: pd.DataFrame,
    capturas: pd.DataFrame,
    snapshot: pd.DataFrame,
    fecha: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Incorpora la foto del día `fecha` (YYYY-MM-DD) al histórico de tramos.

    `snapshot` tiene una fila por producto con id_producto y STATE_COLUMNS.
    Si la fecha ya estaba capturada se deshace primero, así la captura es repetible.
    """
    capturas = capturas.copy()
    if not capturas.empty and fecha < capturas["fecha"].max():
        raise ValueError(f"No se puede capturar {fecha}: ya hay capturas posteriores")
    if fecha in set(capturas["fecha"]):
        precios, capturas = _undo_last_capture(precios, capturas)

    previous = capturas["fecha"].max() if not capturas.empty else None
    snapshot = _clean_state(snapshot.drop_duplicates("id_producto"))

    if precios.empty:
        new_rows = snapshot.assign(fecha_desde=fecha, fecha_hasta=fecha)
        precios = new_rows[PRECIOS_COLUMNS].reset_index(drop=True)
    else:
        precios = precios.copy().reset_index(drop=True)
        last_idx = precios.groupby("id_producto")["fecha_desde"].idxmax()
        last = precios.loc[last_idx, ["id_producto", "fecha_hasta", *STATE_COLUMNS]]
        last = last.reset_index().rename(columns={"index": "_row"})
        merged = snapshot.merge(last, on="id_producto", how="left", suffixes=("", "_prev"))

        same_state = pd.Series(True, index=merged.index)
        for column in STATE_COLUMNS:
            a, b = merged[column], merged[f"{column}_prev"]
            same_state &= (a == b) | (a.isna() & b.isna())
        continues = merged["_row"].notna() & (merged["fecha_hasta"] == previous) & same_state

        precios.loc[merged.loc[continues, "_row"].astype(int), "fecha_hasta"] = fecha
        new_rows = merged.loc[~continues, ["id_producto", *STATE_COLUMNS]]
        new_rows = new_rows.assign(fecha_desde=fecha, fecha_hasta=fecha)
        precios = pd.concat([precios, new_rows[PRECIOS_COLUMNS]], ignore_index=True)

    capturas = pd.concat(
        [capturas, pd.DataFrame([{"fecha": fecha, "productos": len(snapshot)}])],
        ignore_index=True,
    )
    return precios, capturas


def _undo_last_capture(precios: pd.DataFrame, capturas: pd.DataFrame):
    last = capturas["fecha"].max()
    capturas = capturas[capturas["fecha"] != last]
    previous = capturas["fecha"].max() if not capturas.empty else None
    precios = precios[precios["fecha_desde"] != last].copy()
    precios.loc[precios["fecha_hasta"] == last, "fecha_hasta"] = previous
    return precios, capturas


def _clean_state(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["id_producto"] = df["id_producto"].astype(str)
    for column in ["precio", "precio_referencia", "cantidad_unidad"]:
        df[column] = pd.to_numeric(df[column], errors="coerce").round(4)
    df["formato_cantidad"] = df["formato_cantidad"].astype("string").str.strip()
    df["disponible"] = df["disponible"].fillna(True).astype(bool)
    return df[["id_producto", *STATE_COLUMNS]]


# ---------------------------------------------------------------------------
# Tablas derivadas
# ---------------------------------------------------------------------------


def _capture_index(capturas: pd.DataFrame) -> dict[str, int]:
    return {d: i for i, d in enumerate(sorted(capturas["fecha"]))}


def _with_period(precios: pd.DataFrame, capturas: pd.DataFrame) -> pd.DataFrame:
    """Añade `periodo`: número de periodo continuo en el catálogo de cada producto."""
    idx = _capture_index(capturas)
    p = precios.sort_values(["id_producto", "fecha_desde"]).copy()
    p["_i_desde"] = p["fecha_desde"].map(idx)
    p["_i_hasta"] = p["fecha_hasta"].map(idx)
    prev_hasta = p.groupby("id_producto")["_i_hasta"].shift()
    p["_nuevo_periodo"] = prev_hasta.isna() | (p["_i_desde"] != prev_hasta + 1)
    p["periodo"] = p.groupby("id_producto")["_nuevo_periodo"].cumsum().astype(int)
    return p


def derive_catalogo(precios: pd.DataFrame, capturas: pd.DataFrame) -> pd.DataFrame:
    dates = sorted(capturas["fecha"])
    if precios.empty:
        return pd.DataFrame(
            columns=["id_producto", "periodo", "fecha_alta", "ultima_fecha", "fecha_baja",
                     "alta_inicial", "dias_en_catalogo"]
        )
    following = {d: dates[i + 1] for i, d in enumerate(dates[:-1])}
    p = _with_period(precios, capturas)
    cat = (
        p.groupby(["id_producto", "periodo"])
        .agg(fecha_alta=("fecha_desde", "min"), ultima_fecha=("fecha_hasta", "max"))
        .reset_index()
    )
    cat["fecha_baja"] = cat["ultima_fecha"].map(following)  # NaN si sigue en catálogo
    cat["alta_inicial"] = cat["fecha_alta"] == dates[0]
    cat["dias_en_catalogo"] = (
        pd.to_datetime(cat["ultima_fecha"]) - pd.to_datetime(cat["fecha_alta"])
    ).dt.days + 1
    return cat.sort_values(["id_producto", "periodo"], key=_id_sort_key)


def derive_cambios(precios: pd.DataFrame) -> pd.DataFrame:
    """Un evento por cada tramo que cambia de precio, precio de referencia o cantidad
    respecto al tramo anterior del mismo producto.

    Los tramos separados por una ausencia del catálogo también cuentan como cambio si el
    precio es distinto (`tras_ausencia` = True).
    """
    columns = [
        "id_producto", "fecha", "peso_variable", "precio_anterior", "precio_nuevo", "diferencia",
        "variacion_pct", "precio_referencia_anterior", "precio_referencia_nuevo",
        "variacion_referencia_pct", "cantidad_anterior", "cantidad_nueva", "formato_cantidad",
        "tipo", "cambio_cantidad", "reduflacion", "dias_precio_anterior", "tras_ausencia",
        "resultado_bajada", "terminacion_centimos",
    ]
    if precios.empty:
        return pd.DataFrame(columns=columns)

    p = precios.sort_values(["id_producto", "fecha_desde"]).reset_index(drop=True)
    g = p.groupby("id_producto")
    prev = pd.DataFrame(
        {
            "precio_anterior": g["precio"].shift(),
            "ref_anterior": g["precio_referencia"].shift(),
            "cantidad_anterior": g["cantidad_unidad"].shift(),
            "formato_anterior": g["formato_cantidad"].shift(),
            "desde_anterior": g["fecha_desde"].shift(),
            "hasta_anterior": g["fecha_hasta"].shift(),
        }
    )
    p = pd.concat([p, prev], axis=1)
    p = p[p["desde_anterior"].notna()].copy()

    variable = peso_variable(precios)
    p["peso_variable"] = p["id_producto"].map(variable).fillna(False).astype(bool)
    # En productos de peso variable el precio que se compara es el precio por kg/l.
    p["comparable"] = p["precio"].where(~p["peso_variable"], p["precio_referencia"])
    p["comparable_anterior"] = p["precio_anterior"].where(~p["peso_variable"], p["ref_anterior"])

    comparable_cambia = p["comparable"].round(4) != p["comparable_anterior"].round(4)
    ref_cambia = p["precio_referencia"].round(4) != p["ref_anterior"].round(4)
    cantidad_cambia = (p["cantidad_unidad"].round(4) != p["cantidad_anterior"].round(4)) & (
        p["cantidad_unidad"].notna() & p["cantidad_anterior"].notna()
    )
    relevante = comparable_cambia | (~p["peso_variable"] & (ref_cambia | cantidad_cambia))
    p = p[relevante].copy()
    cantidad_cambia = cantidad_cambia.loc[p.index] & ~p["peso_variable"]
    if p.empty:
        return pd.DataFrame(columns=columns)

    fecha = pd.to_datetime(p["fecha_desde"])
    out = pd.DataFrame(
        {
            "id_producto": p["id_producto"],
            "fecha": p["fecha_desde"],
            "peso_variable": p["peso_variable"],
            "precio_anterior": p["comparable_anterior"],
            "precio_nuevo": p["comparable"],
            "diferencia": (p["comparable"] - p["comparable_anterior"]).round(4),
            "variacion_pct": (p["comparable"] / p["comparable_anterior"] - 1).round(6),
            "precio_referencia_anterior": p["ref_anterior"],
            "precio_referencia_nuevo": p["precio_referencia"],
            "variacion_referencia_pct": (p["precio_referencia"] / p["ref_anterior"] - 1).round(6),
            "cantidad_anterior": p["cantidad_anterior"],
            "cantidad_nueva": p["cantidad_unidad"],
            "formato_cantidad": p["formato_cantidad"],
            "dias_precio_anterior": (
                pd.to_datetime(p["hasta_anterior"]) - pd.to_datetime(p["desde_anterior"])
            ).dt.days + 1,
            "tras_ausencia": (fecha - pd.to_datetime(p["hasta_anterior"])).dt.days > 1,
        }
    )
    sube = out["precio_nuevo"] > out["precio_anterior"]
    baja = out["precio_nuevo"] < out["precio_anterior"]
    out["tipo"] = "sin cambio de precio"
    out.loc[sube, "tipo"] = "subida"
    out.loc[baja, "tipo"] = "bajada"
    mismo_formato = p["formato_cantidad"].fillna("") == p["formato_anterior"].fillna("")
    out["cambio_cantidad"] = cantidad_cambia & mismo_formato
    # Reduflación: menos cantidad en el envase y sube el precio por kg/l (más de un 1 %).
    out["reduflacion"] = (
        out["cambio_cantidad"]
        & (out["cantidad_nueva"] < out["cantidad_anterior"])
        & (out["variacion_referencia_pct"] > 0.01)
    )
    out["terminacion_centimos"] = (p["precio"] * 100).round().astype("Int64") % 10
    out["resultado_bajada"] = _classify_drops(out, precios, variable)
    return out[columns].sort_values(["fecha", "id_producto"])


def peso_variable(precios: pd.DataFrame) -> pd.Series:
    """True para productos que se venden a peso (fruta, carne, pescado en bandeja…).

    Se detectan porque la cantidad cambia a menudo (2 o más veces) o porque cambia
    la cantidad sin que se mueva el precio por kg/l.
    """
    p = precios.sort_values(["id_producto", "fecha_desde"])
    g = p.groupby("id_producto")
    qty_prev = g["cantidad_unidad"].shift()
    ref_prev = g["precio_referencia"].shift()
    qty_change = (p["cantidad_unidad"].round(4) != qty_prev.round(4)) & qty_prev.notna()
    ref_stable = ((p["precio_referencia"] / ref_prev - 1).abs() < 0.01) & ref_prev.notna()
    frame = pd.DataFrame(
        {"id": p["id_producto"], "q": qty_change, "qs": qty_change & ref_stable}
    )
    agg = frame.groupby("id").agg(q=("q", "sum"), qs=("qs", "sum"))
    return (agg["q"] >= 2) | (agg["qs"] >= 1)


def _classify_drops(cambios: pd.DataFrame, precios: pd.DataFrame, variable: pd.Series) -> pd.Series:
    """Para cada bajada: 'rebaja temporal' si en DIAS_OBSERVACION_BAJADA días el precio
    vuelve a estar igual o por encima del anterior; 'bajada consolidada' si no vuelve y
    ya han pasado esos días; 'en observación' si aún no ha pasado el plazo."""
    result = pd.Series(pd.NA, index=cambios.index, dtype="string")
    drops = cambios[cambios["tipo"] == "bajada"]
    if drops.empty:
        return result
    last_capture = pd.to_datetime(precios["fecha_hasta"].max())
    wanted = set(drops["id_producto"])
    subset = precios[precios["id_producto"].isin(wanted)].sort_values("fecha_desde")
    by_product = {
        pid: list(
            zip(
                pd.to_datetime(g["fecha_desde"]),
                g["precio_referencia"] if bool(variable.get(pid, False)) else g["precio"],
            )
        )
        for pid, g in subset.groupby("id_producto")
    }
    window = timedelta(days=DIAS_OBSERVACION_BAJADA)
    for idx, row in drops.iterrows():
        start = pd.to_datetime(row["fecha"])
        limit = start + window
        recovered = any(
            start < desde <= limit and precio >= row["precio_anterior"]
            for desde, precio in by_product.get(row["id_producto"], [])
        )
        if recovered:
            result[idx] = "rebaja temporal"
        elif last_capture >= limit:
            result[idx] = "bajada consolidada"
        else:
            result[idx] = "en observación"
    return result


def derive_cesta(precios: pd.DataFrame, capturas: pd.DataFrame) -> pd.DataFrame:
    """Coste diario de cada producto de las cestas de data/cestas.csv.

    coste = cantidad fija (kg, l o ud) × precio por kg, l o ud de ese día. Así la cesta nota
    también la reduflación. Si un día el producto no está a la venta se usa su último precio
    conocido, para que la cesta no "abarate" por un producto que falta.
    """
    columns = ["clave", "fecha", "precio_unidad", "coste"]
    path = DATA / "cestas.csv"
    if not path.exists() or precios.empty:
        return pd.DataFrame(columns=columns)
    cestas = pd.read_csv(path, dtype={"id_producto": str})
    dates = pd.DataFrame({"fecha": sorted(capturas["fecha"])})
    dates["_f"] = pd.to_datetime(dates["fecha"])
    rows = []
    for item in cestas.itertuples(index=False):
        tramos = precios[precios["id_producto"] == item.id_producto].sort_values("fecha_desde")
        if tramos.empty:
            continue
        tramos = tramos.assign(_f=pd.to_datetime(tramos["fecha_desde"]))
        joined = pd.merge_asof(dates, tramos[["_f", "precio_referencia"]], on="_f",
                               direction="backward").dropna(subset=["precio_referencia"])
        joined["clave"] = item.clave
        joined["precio_unidad"] = joined["precio_referencia"]
        joined["coste"] = (joined["precio_referencia"] * item.cantidad).round(4)
        rows.append(joined[columns])
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.concat(rows, ignore_index=True).sort_values(["clave", "fecha"])


def finalize_productos(
    productos: pd.DataFrame, precios: pd.DataFrame, capturas: pd.DataFrame
) -> pd.DataFrame:
    productos = productos.copy()
    for column in PRODUCTOS_COLUMNS:
        if column not in productos.columns:
            productos[column] = pd.NA
    if precios.empty:
        return productos
    last_capture = capturas["fecha"].max()
    span = precios.groupby("id_producto").agg(
        primera_fecha=("fecha_desde", "min"), ultima_fecha=("fecha_hasta", "max")
    )
    last_rows = precios.loc[precios.groupby("id_producto")["fecha_desde"].idxmax()].set_index(
        "id_producto"
    )
    productos = productos.drop(
        columns=["primera_fecha", "ultima_fecha", "activo", "precio_actual",
                 "precio_referencia_actual"]
    ).merge(span, left_on="id_producto", right_index=True, how="left")
    productos["activo"] = productos["ultima_fecha"] == last_capture
    productos["precio_actual"] = productos["id_producto"].map(last_rows["precio"])
    productos["precio_referencia_actual"] = productos["id_producto"].map(
        last_rows["precio_referencia"]
    )
    productos["marca_propia"] = productos["marca"].isin(MARCAS_PROPIAS)
    productos["peso_variable"] = (
        productos["id_producto"].map(peso_variable(precios)).fillna(False).astype(bool)
    )
    return productos.sort_values("id_producto", key=_id_sort_key)


def upsert_productos(productos: pd.DataFrame, attrs: pd.DataFrame) -> pd.DataFrame:
    """Actualiza los atributos descriptivos con los más recientes conservando la marca."""
    attr_columns = [
        "id_producto", "producto", "formato_envase", "unidad_venta", "url_imagen",
        "id_categoria", "categoria", "id_subcategoria", "subcategoria",
    ]
    attrs = attrs.reindex(columns=attr_columns).drop_duplicates("id_producto", keep="last")
    marcas = productos.set_index("id_producto")["marca"] if not productos.empty else pd.Series()
    old = productos[~productos["id_producto"].isin(attrs["id_producto"])]
    new = attrs.copy()
    new["marca"] = new["id_producto"].map(marcas)
    return pd.concat([old, new], ignore_index=True)


def today_madrid() -> str:
    from zoneinfo import ZoneInfo
    from datetime import datetime

    return datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()


__all__ = [
    "apply_snapshot", "derive_cambios", "derive_catalogo", "load", "save",
    "upsert_productos", "today_madrid", "date",
]
