"""Captura diaria: descarga el catálogo de una provincia y actualiza los CSV de data/.

Uso:
    python scripts/capturar.py                 # captura de hoy (hora de Madrid)
    python scripts/capturar.py --sin-ipc       # sin actualizar el IPC
    python scripts/capturar.py --max-marcas 0  # sin consultar marcas nuevas
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from mercaproper import CODIGO_POSTAL, PROVINCIA  # noqa: E402
from mercaproper import store  # noqa: E402
from mercaproper.client import MercadonaClient  # noqa: E402
from mercaproper.enrich import fetch_ipc, fill_brands  # noqa: E402
from mercaproper.normalize import extract_products, flatten_categories, product_row  # noqa: E402

# Si hoy salen muchos menos productos que en la última captura, algo ha fallado:
# mejor no guardar que registrar bajas falsas.
MIN_RATIO_PRODUCTOS = 0.85


def main() -> None:
    args = parse_args()
    fecha = args.fecha or store.today_madrid()
    client = MercadonaClient(delay_seconds=args.delay)
    warehouse = client.set_postal_code(CODIGO_POSTAL)
    print(f"Capturando {PROVINCIA} ({CODIGO_POSTAL}), almacén {warehouse}, fecha {fecha}")

    rows = []
    categories = flatten_categories(client.categories())
    for i, category in enumerate(categories, start=1):
        payload = client.category(category["id_subcategoria"])
        products = extract_products(payload)
        rows.extend(product_row(p, category) for p in products)
        print(f"[{i}/{len(categories)}] {category['subcategoria']}: {len(products)}")

    snapshot = pd.DataFrame(rows).drop_duplicates("id_producto", keep="first")
    precios, capturas, productos = store.load()

    if not capturas.empty:
        previous = capturas.loc[capturas["fecha"] != fecha, "productos"]
        if not previous.empty and len(snapshot) < MIN_RATIO_PRODUCTOS * previous.iloc[-1]:
            sys.exit(
                f"Solo {len(snapshot)} productos frente a {previous.iloc[-1]} en la última "
                "captura. No guardo nada."
            )

    precios, capturas = store.apply_snapshot(precios, capturas, snapshot, fecha)
    productos = store.upsert_productos(productos, snapshot)
    if args.max_marcas > 0:
        productos = fill_brands(productos, client, limit=args.max_marcas)

    if not args.sin_ipc:
        try:
            store.write_csv(fetch_ipc(), "ipc.csv")
        except Exception as error:  # el IPC no debe tumbar la captura de precios
            print(f"No se pudo actualizar el IPC: {error}")

    store.save(precios, capturas, productos)
    print(f"Guardado: {len(snapshot)} productos, {len(precios)} tramos de precio en total")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fecha", help="Fecha a registrar (YYYY-MM-DD). Por defecto, hoy.")
    parser.add_argument("--delay", type=float, default=0.4, help="Pausa entre peticiones (s)")
    parser.add_argument("--max-marcas", type=int, default=1500, help="Fichas de marca por día")
    parser.add_argument("--sin-ipc", action="store_true", help="No actualizar el IPC")
    return parser.parse_args()


if __name__ == "__main__":
    main()
