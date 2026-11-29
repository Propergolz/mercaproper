"""Convierte las respuestas de la API en filas planas."""

from __future__ import annotations

from typing import Any


def flatten_categories(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Devuelve una fila por subcategoría con su categoría padre."""
    rows = []
    for section in payload.get("results", []):
        for category in section.get("categories", []):
            rows.append(
                {
                    "id_categoria": section.get("id"),
                    "categoria": section.get("name"),
                    "id_subcategoria": category.get("id"),
                    "subcategoria": category.get("name"),
                }
            )
    return rows


def extract_products(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Recorre el JSON de una subcategoría y devuelve los productos sin duplicados."""
    found: list[dict[str, Any]] = []
    seen: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if "price_instructions" in value and value.get("id") is not None:
                key = str(value["id"])
                if key not in seen:
                    seen.add(key)
                    found.append(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(payload)
    return found


def product_row(product: dict[str, Any], category: dict[str, Any]) -> dict[str, Any]:
    price = product.get("price_instructions") or {}
    return {
        "id_producto": str(product.get("id")),
        "producto": product.get("display_name") or product.get("name"),
        "formato_envase": product.get("packaging"),
        "unidad_venta": build_sales_unit(product),
        "url_imagen": product.get("thumbnail"),
        "id_categoria": category.get("id_categoria"),
        "categoria": category.get("categoria"),
        "id_subcategoria": category.get("id_subcategoria"),
        "subcategoria": category.get("subcategoria"),
        "precio": to_float(price.get("unit_price")),
        "precio_referencia": to_float(price.get("bulk_price")),
        "cantidad_unidad": to_float(price.get("unit_size")),
        "formato_cantidad": price.get("size_format"),
        "disponible": bool(product.get("published", True)),
    }


def build_sales_unit(product: dict[str, Any]) -> str | None:
    """Texto legible de la unidad de venta: "6 botellines x 0,25 l", "Bandeja 0,95 kg"…"""
    price = product.get("price_instructions") or {}
    packaging = product.get("packaging")
    total_units = price.get("total_units")
    pack_size = price.get("pack_size")
    unit_name = price.get("unit_name")
    unit_size = price.get("unit_size")
    size_format = price.get("size_format")

    if price.get("is_pack") is True:
        label = unit_name or "ud."
        if total_units and pack_size and size_format:
            return f"{_fmt(total_units)} {label} x {_fmt(pack_size)} {size_format}"
        if total_units:
            return f"{_fmt(total_units)} {label}"
    if packaging and unit_size and size_format:
        return f"{packaging} {_fmt(unit_size)} {size_format}"
    if unit_size and size_format:
        return f"{_fmt(unit_size)} {size_format}"
    if packaging:
        return str(packaging)
    if total_units and unit_name:
        return f"{_fmt(total_units)} {unit_name}"
    return None


def to_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _fmt(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(number)) if number.is_integer() else f"{number:g}".replace(".", ",")
