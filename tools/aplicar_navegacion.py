"""Añade la barra lateral de navegación al informe PBIR ya existente.

    python tools/aplicar_navegacion.py

A diferencia de generar_pbip.py, este script NO regenera el informe: modifica los ficheros
que hay en powerbi/ y respeta lo que se haya cambiado a mano en Power BI Desktop.

- Barra vertical verde-900 a la izquierda, con el logo blanco arriba y un botón por página.
- El título de cada página pasa a la derecha del logo.
- El resto de visuales se desplazan y se estrechan en proporción para dejar sitio a la barra.
- Se quita el logo del pie (ahora está arriba a la izquierda).

Es idempotente: si la página ya tiene barra, la reconstruye sin volver a desplazar nada.
Cierra Power BI Desktop antes de ejecutarlo.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "powerbi" / "Mercaproper.Report"
PAGES = REPORT / "definition" / "pages"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/1.0.0/schema.json"

VERDE_900, VERDE_700, VERDE_500, VERDE_100 = "#0A5848", "#0D6B57", "#108261", "#E5EFE9"
MOSTAZA, BLANCO = "#F0B44C", "#FFFFFF"
LOGO_BLANCO = "logo-ayuda-excel-blanco.png"

W = 1280
RAIL = 200                    # ancho de la barra lateral
OLD_X0, OLD_CW = 24, 1232     # zona útil antes de la barra
NEW_X0 = RAIL + 16            # zona útil después de la barra
NEW_CW = W - 24 - NEW_X0
SCALE = NEW_CW / OLD_CW
PREFIX = "nav"                # nombre de los visuales que añade este script

# Nombre corto de cada página en la barra
LABELS = {
    "resumen": "Resumen",
    "categorias": "Categorías",
    "productos": "Rankings",
    "evolucion": "Evolución por producto",
    "frecuencia": "Frecuencia de cambios",
    "patrones": "Cuándo y cuánto",
    "marcas": "Marca propia",
    "reduflacion": "Reduflación y rebajas",
    "catalogo": "Catálogo",
    "cesta": "Cesta de la compra",
    "ipc": "Mercadona frente al IPC",
}


def lit(value: str) -> dict:
    return {"expr": {"Literal": {"Value": value}}}


def text(value: str) -> dict:
    return lit("'" + value.replace("'", "''") + "'")


def color(hex_color: str) -> dict:
    return {"solid": {"color": lit(f"'{hex_color}'")}}


NO_CONTAINER = {
    "background": [{"properties": {"show": lit("false")}}],
    "border": [{"properties": {"show": lit("false")}}],
    "title": [{"properties": {"show": lit("false")}}],
    "dropShadow": [{"properties": {"show": lit("false")}}],
    "visualHeader": [{"properties": {"show": lit("false")}}],
}


def container(name: str, x: float, y: float, w: float, h: float, z: int, visual: dict) -> dict:
    return {
        "$schema": SCHEMA,
        "name": name,
        "position": {"x": x, "y": y, "z": z, "width": w, "height": h, "tabOrder": z},
        "visual": visual,
    }


def rail() -> dict:
    return container(f"{PREFIX}00rail", 0, 0, RAIL, 720, 1, {
        "visualType": "shape",
        "objects": {
            "shape": [{"properties": {"tileShape": lit("'rectangle'")}}],
            "fill": [{"properties": {"show": lit("true"), "fillColor": color(VERDE_900),
                                     "transparency": lit("0D")},
                      "selector": {"id": "default"}}],
            "outline": [{"properties": {"show": lit("false")}, "selector": {"id": "default"}}],
        },
        "visualContainerObjects": NO_CONTAINER,
    })


def logo() -> dict:
    return container(f"{PREFIX}01logo", 20, 18, 160, 63, 2, {
        "visualType": "image",
        "objects": {
            "general": [{"properties": {"imageUrl": {"expr": {"ResourcePackageItem": {
                "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": LOGO_BLANCO}}}}}],
            "imageScaling": [{"properties": {"imageScalingType": lit("'Fit'")}}],
        },
        "visualContainerObjects": NO_CONTAINER,
    })


def label(name: str, value: str, y: float, h: float, size: str, color_hex: str, z: int) -> dict:
    paragraphs = [{"textRuns": [{"value": value, "textStyle": {
        "fontFamily": "Montserrat", "fontSize": size, "fontWeight": "bold", "color": color_hex}}]}]
    return container(name, 16, y, RAIL - 32, h, z, {
        "visualType": "textbox",
        "objects": {"general": [{"properties": {"paragraphs": paragraphs}}]},
        "visualContainerObjects": NO_CONTAINER,
    })


def button(index: int, target: str, current: bool, y: float) -> dict:
    fill = VERDE_500 if current else VERDE_900
    font = BLANCO if current else VERDE_100
    state = lambda props, sid: {"properties": props, "selector": {"id": sid}}  # noqa: E731
    return container(f"{PREFIX}{10 + index:02d}{target}", 12, y, RAIL - 24, 38, 100 + index, {
        "visualType": "actionButton",
        "objects": {
            "icon": [state({"show": lit("false")}, "default")],
            "text": [
                state({
                    "show": lit("true"), "text": text(LABELS.get(target, target)),
                    "fontColor": color(font), "fontSize": lit("10D"),
                    "fontFamily": lit("'Montserrat'"), "bold": lit("true" if current else "false"),
                    "horizontalAlignment": lit("'left'"), "verticalAlignment": lit("'middle'"),
                    "leftMargin": lit("12D"),
                }, "default"),
                state({"fontColor": color(BLANCO)}, "hover"),
            ],
            "fill": [
                state({"show": lit("true"), "fillColor": color(fill), "transparency": lit("0D")}, "default"),
                state({"show": lit("true"), "fillColor": color(VERDE_700), "transparency": lit("0D")}, "hover"),
                state({"show": lit("true"), "fillColor": color(VERDE_500), "transparency": lit("0D")}, "press"),
            ],
            "outline": [state({"show": lit("false")}, "default")],
            "shape": [{"properties": {"tileShape": lit("'rectangleRounded'"),
                                      "rectangleRoundedCurve": lit("6L")}}],
        },
        "visualContainerObjects": {
            **NO_CONTAINER,
            "visualLink": [{"properties": {
                "show": lit("true"), "type": lit("'PageNavigation'"),
                "navigationSection": lit(f"'{target}'"),
            }}],
        },
    })


def remove_visual(folder: Path) -> None:
    """Borra un visual. Si Windows no deja borrar la carpeta (OneDrive o Desktop la tienen
    abierta), se queda vacía y se avisa al final."""
    for f in folder.rglob("*"):
        if f.is_file():
            f.unlink()
    try:
        folder.rmdir()
    except OSError:
        LEFTOVERS.append(folder)


LEFTOVERS: list[Path] = []


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def relayout(visuals: list[tuple[Path, dict]]) -> None:
    """Desplaza el contenido a la derecha de la barra y coloca el título junto al logo."""
    header = None
    top_slicers = []
    for path, v in visuals:
        pos, vtype = v["position"], v["visual"]["visualType"]
        if vtype == "image" and pos["y"] > 600:          # logo antiguo del pie
            remove_visual(path.parent)
            continue
        if vtype == "textbox" and pos["y"] < 40 and pos["x"] < 100:
            header = (path, v)
            continue
        if vtype == "slicer" and pos["y"] < 90:          # filtros de la cabecera: se quedan
            top_slicers.append(pos)
            continue
        pos["x"] = round(NEW_X0 + (pos["x"] - OLD_X0) * SCALE, 2)
        pos["width"] = round(pos["width"] * SCALE, 2)
        save(path, v)
    if header:
        path, v = header
        right = min((p["x"] for p in top_slicers), default=W - 24)
        v["position"].update({"x": NEW_X0, "y": 14, "width": round(right - NEW_X0 - 12, 2), "height": 88})
        save(path, v)


def main() -> None:
    pages = load(PAGES / "pages.json")["pageOrder"]
    for page in pages:
        visuals_dir = PAGES / page / "visuals"
        existing = sorted(visuals_dir.glob("*/visual.json"))
        has_nav = any(p.parent.name.startswith(PREFIX) for p in existing)
        for p in existing:
            if p.parent.name.startswith(PREFIX):
                remove_visual(p.parent)
        if not has_nav:
            relayout([(p, load(p)) for p in existing if not p.parent.name.startswith(PREFIX)])

        new = [rail(), logo(),
               label(f"{PREFIX}02titulo", "PÁGINAS", 112, 26, "8pt", MOSTAZA, 3),
               label(f"{PREFIX}03web", "ayudaexcel.com", 676, 30, "8pt", MOSTAZA, 4)]
        y = 140
        for i, target in enumerate(pages):
            new.append(button(i, target, target == page, y))
            y += 42
        for v in new:
            save(visuals_dir / v["name"] / "visual.json", v)
        print(f"{page}: barra lateral con {len(pages)} botones")

    # Registrar el logo blanco en el informe
    shutil.copyfile(ROOT / "assets" / LOGO_BLANCO,
                    REPORT / "StaticResources" / "RegisteredResources" / LOGO_BLANCO)
    report_path = REPORT / "definition" / "report.json"
    report = load(report_path)
    for package in report["resourcePackages"]:
        if package["name"] == "RegisteredResources":
            if not any(i["name"] == LOGO_BLANCO for i in package["items"]):
                package["items"].append({"name": LOGO_BLANCO, "path": LOGO_BLANCO, "type": "Image"})
    save(report_path, report)

    # El tema no debe pintar caja ni título en la barra y sus botones
    theme_path = REPORT / "StaticResources" / "RegisteredResources" / "AyudaExcel.json"
    theme = load(theme_path)
    plain = {"background": [{"show": False}], "border": [{"show": False}],
             "dropShadow": [{"show": False}], "title": [{"show": False}],
             "visualHeader": [{"show": False}]}
    for vtype in ("shape", "actionButton", "basicShape"):
        theme["visualStyles"][vtype] = {"*": plain}
    save(theme_path, theme)
    for folder in LEFTOVERS:
        print(f"Aviso: carpeta vacía que no se pudo borrar: {folder.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
