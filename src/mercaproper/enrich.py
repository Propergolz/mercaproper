"""Datos que no vienen en el listado de categorías: la marca (ficha de producto) y el IPC."""

from __future__ import annotations

import pandas as pd
import requests

from .client import MercadonaClient

SIN_MARCA = "(sin marca)"
DESCONOCIDA = "(desconocida)"

# Series del IPC del INE (base 2025, ECOICOP ver.2), índices mensuales.
SERIES_IPC = {
    "IPC290755": "Nacional",
    "IPC294168": "Comunitat Valenciana",
}
INE_URL = "https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/{code}"


def fill_brands(productos: pd.DataFrame, client: MercadonaClient, limit: int) -> pd.DataFrame:
    """Consulta la ficha de los productos sin marca, como mucho `limit` por ejecución."""
    productos = productos.copy()
    productos["marca"] = productos["marca"].astype("object")
    sin_marca = productos[productos["marca"].isna()]
    if "activo" in sin_marca.columns:  # primero los que siguen a la venta
        sin_marca = sin_marca.sort_values("activo", ascending=False, kind="stable")
    pending = sin_marca["id_producto"].tolist()[:limit]
    if not pending:
        return productos
    print(f"Consultando la marca de {len(pending)} productos")
    brands: dict[str, str] = {}
    for i, product_id in enumerate(pending, start=1):
        try:
            detail = client.product(product_id)
        except requests.RequestException as error:
            print(f"  No se pudo leer el producto {product_id}: {error}")
            continue
        if detail is None:  # ya no existe la ficha (producto descatalogado)
            brands[product_id] = DESCONOCIDA
            continue
        brand = detail.get("brand")
        brands[product_id] = brand.strip() if isinstance(brand, str) and brand.strip() else SIN_MARCA
        if i % 250 == 0:
            print(f"  {i}/{len(pending)}")
    mask = productos["id_producto"].isin(brands)
    productos.loc[mask, "marca"] = productos.loc[mask, "id_producto"].map(brands)
    return productos


def fetch_ipc(months: int = 120) -> pd.DataFrame:
    rows = []
    for code, ambito in SERIES_IPC.items():
        response = requests.get(INE_URL.format(code=code), params={"nult": months}, timeout=60)
        response.raise_for_status()
        for point in response.json().get("Data", []):
            if point.get("Valor") is None:
                continue
            rows.append(
                {
                    "fecha": f"{point['Anyo']:04d}-{point['FK_Periodo']:02d}-01",
                    "ambito": ambito,
                    "serie": code,
                    "indice": point["Valor"],
                }
            )
    return pd.DataFrame(rows).sort_values(["ambito", "fecha"])
