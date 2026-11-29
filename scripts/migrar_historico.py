"""Importa el histórico de una provincia desde el repo mercadona-price-history.

Uso (una sola vez, con el repo viejo clonado en local):
    python scripts/migrar_historico.py RUTA_AL_REPO_VIEJO [--ubicacion valencia_46001]

Reconstruye data/precios.csv, data/capturas.csv y data/productos.csv día a día a partir de
data/powerbi/precios_diarios/*.csv. Borra lo que hubiera antes en data/.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from mercaproper import store  # noqa: E402

DAILY_COLUMNS = [
    "fecha_snapshot", "id_producto", "id_ubicacion", "precio", "precio_referencia",
    "cantidad_unidad", "formato_cantidad", "disponible",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_viejo", type=Path)
    parser.add_argument("--ubicacion", default="valencia_46001")
    args = parser.parse_args()

    powerbi = args.repo_viejo / "data" / "powerbi"
    files = sorted((powerbi / "precios_diarios").glob("fecha_snapshot=*.csv"))
    if not files:
        sys.exit(f"No hay ficheros diarios en {powerbi / 'precios_diarios'}")

    precios = pd.DataFrame(columns=store.PRECIOS_COLUMNS)
    capturas = pd.DataFrame(columns=store.CAPTURAS_COLUMNS)
    seen: set[str] = set()
    for path in files:
        day = pd.read_csv(path, dtype={"id_producto": str}, usecols=DAILY_COLUMNS)
        day = day[day["id_ubicacion"] == args.ubicacion]
        if day.empty:
            print(f"{path.name}: sin datos de {args.ubicacion}, se omite")
            continue
        fecha = day["fecha_snapshot"].iloc[0]
        precios, capturas = store.apply_snapshot(precios, capturas, day, fecha)
        seen.update(day["id_producto"])
        print(f"{fecha}: {len(day)} productos, {len(precios)} tramos acumulados")

    old = pd.read_csv(powerbi / "productos.csv", dtype={"id_producto": str})
    old = old[old["id_producto"].isin(seen)]
    attrs = pd.DataFrame(
        {
            "id_producto": old["id_producto"],
            "producto": old["producto"],
            "formato_envase": old["formato_envase"],
            "unidad_venta": old["unidad_venta"],
            "url_imagen": old["url_imagen"],
            "id_categoria": old["id_seccion"],
            "categoria": old["seccion"],
            "id_subcategoria": old["id_categoria"],
            "subcategoria": old["categoria"],
        }
    )
    productos = store.upsert_productos(pd.DataFrame(columns=store.PRODUCTOS_COLUMNS), attrs)
    missing = seen - set(productos["id_producto"])
    if missing:
        print(f"Aviso: {len(missing)} productos sin ficha en productos.csv del repo viejo")
        productos = pd.concat(
            [productos, pd.DataFrame({"id_producto": sorted(missing)})], ignore_index=True
        )

    store.save(precios, capturas, productos)
    print(f"Migración terminada: {len(capturas)} días, {len(precios)} tramos, "
          f"{len(productos)} productos")


if __name__ == "__main__":
    main()
