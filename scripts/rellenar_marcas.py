"""Rellena la marca de todos los productos que aún no la tienen (consulta la ficha de cada uno).

La captura diaria ya lo hace poco a poco; este script sirve para hacerlo de una vez.
    python scripts/rellenar_marcas.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mercaproper import CODIGO_POSTAL, store  # noqa: E402
from mercaproper.client import MercadonaClient  # noqa: E402
from mercaproper.enrich import fill_brands  # noqa: E402


def main() -> None:
    precios, capturas, productos = store.load()
    client = MercadonaClient()
    client.set_postal_code(CODIGO_POSTAL)
    # Por tandas, guardando cada vez: si se corta, no se pierde lo avanzado.
    while productos["marca"].isna().any():
        before = productos["marca"].isna().sum()
        productos = fill_brands(productos, client, limit=500)
        store.save(precios, capturas, productos)
        if productos["marca"].isna().sum() == before:
            break  # nada nuevo (errores de red): no insistir
        print(f"Quedan {productos['marca'].isna().sum()} productos sin marca")
    print(productos["marca"].value_counts().head(20))


if __name__ == "__main__":
    main()
