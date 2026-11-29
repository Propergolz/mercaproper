"""Crea data/cestas.csv con dos cestas de la compra.

    python tools/crear_cestas.py

1. "IPC (INE)": una partida por cada subclase de gasto del IPC que se compra en un
   supermercado (alimentación, bebidas, limpieza, celulosa, higiene personal y mascotas), con
   las ponderaciones oficiales del INE para 2026 (tabla 76159). Cada partida se representa con
   uno o varios productos de Mercadona (el más barato por kilo, litro o unidad que encaja). Las
   cantidades se calculan para que el primer día cada partida pese en la cesta lo mismo que en
   el IPC, con un total de 100 €.

2. "Estilo OCU": la OCU no publica la lista de su cesta. Se imita el criterio de su "cesta
   económica": para cada definición de producto básico se toma el más barato del
   establecimiento (por kilo o litro) y se compra un envase. Incluye productos que la OCU cita
   en su estudio de 2026 (plátanos de Canarias, café molido mezcla, huevos, chocolate con leche,
   yogur natural, bebida de arroz, detergente, servilletas...).

Las cantidades se fijan el primer día y no cambian: si un envase trae menos producto, la cesta
lo nota porque se valora con el precio por kilo, litro o unidad.
Solo se eligen productos que estaban a la venta el primer día y siguen hoy.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TOTAL_INE = 100.0

# (partida del IPC, ponderación INE 2026 por mil, [(subcategoría, patrón del nombre), ...])
INE = [
    ("Pan y productos de panadería", 16.791, [("Pan de horno", r"^Barra de pan$")]),
    ("Cereales", 0.851, [("Arroz", r"^Arroz redondo")]),
    ("Harina de cereales", 0.265, [("Harina y preparado repostería", r"^Harina de trigo")]),
    ("Cereales de desayuno", 0.705, [("Cereales", r"^Cereales copos de maíz")]),
    ("Pastas alimenticias", 1.285, [("Pasta y fideos", r"^Macarr|^Espagueti")]),
    ("Otros productos a base de cereales", 1.298, [("Galletas", r"^Galletas María")]),
    ("Carne fresca", 22.899, [("Aves y pollo", r"^Pechuga"), ("Cerdo", r"^Lomo"),
                              ("Hamburguesas y picadas", r"picada")]),
    ("Carne curada y fiambres", 15.072, [("Jamón serrano", r"^Jamón serrano"),
                                         ("Embutido curado", r"^Chorizo"),
                                         ("Aves y jamón cocido", r"^Jamón cocido")]),
    ("Preparados de carne", 2.895, [("Bacón y salchichas", r"^Salchichas")]),
    ("Pescado fresco o congelado", 8.61, [("Pescado fresco", r"^(Rodajas|Porciones) de merluza"),
                                          ("Pescado", r"merluza")]),
    ("Pescado seco, salado o ahumado", 1.141, [("Salazones y ahumados", r"Bacalao|Salmón ahumado")]),
    ("Preparados de pescado", 3.477, [("Atún y otras conservas de pescado", r"^Atún claro")]),
    ("Marisco", 2.938, [("Marisco", r"Langostino|Gamba|Mejill")]),
    ("Preparados de marisco", 1.748, [("Berberechos y mejillones", r"Mejillones")]),
    ("Leche entera", 1.701, [("Leche y bebidas vegetales", r"^Leche entera")]),
    ("Leche desnatada y semidesnatada", 2.385, [("Leche y bebidas vegetales", r"^Leche semidesnatada")]),
    ("Bebidas vegetales", 0.474, [("Leche y bebidas vegetales", r"^Bebida de (soja|avena|arroz)")]),
    ("Queso", 5.884, [("Queso curado, semicurado y tierno", r"^Queso"),
                      ("Queso lonchas, rallado y en porciones", r"^Queso")]),
    ("Yogur", 3.061, [("Yogures naturales y sabores", r"^Yogur natural")]),
    ("Postres lácteos", 1.041, [("Flan y natillas", r"^Natillas|^Flan")]),
    ("Huevos", 2.324, [("Huevos", r"^Huevos (medianos|grandes)")]),
    ("Aceites", 6.47, [("Aceite, vinagre y sal", r"^Aceite de oliva"),
                       ("Aceite, vinagre y sal", r"^Aceite de girasol")]),
    ("Mantequilla", 0.503, [("Mantequilla y margarina", r"^Mantequilla")]),
    ("Plátanos y frutas tropicales", 3.593, [("Fruta", r"^Plátano")]),
    ("Cítricos", 2.277, [("Fruta", r"^Naranja|^Mandarina")]),
    ("Fruta de hueso y pepita", 3.125, [("Fruta", r"^Manzana|^Pera")]),
    ("Bayas", 1.154, [("Fruta", r"^Fres|^Arándano")]),
    ("Otras frutas", 2.545, [("Fruta", r"^Melón|^Sandía|^Uva|^Kiwi")]),
    ("Frutos secos", 0.942, [("Frutos secos y fruta desecada", r"^Almendra|^Nueces|^Cacahuete")]),
    ("Fruta en conserva", 2.111, [("Conservas de verdura y frutas", r"Melocotón|Piña")]),
    ("Hortalizas de hoja", 2.399, [("Lechuga y ensalada preparada", r"^Lechuga")]),
    ("Hortalizas de fruto", 3.438, [("Verdura", r"^Tomates? (pera|ensalada)"),
                                    ("Verdura", r"^Pimiento"), ("Verdura", r"^Calabac")]),
    ("Judías verdes", 0.588, [("Verdura", r"^Judía")]),
    ("Otras hortalizas", 2.685, [("Verdura", r"^Zanahorias?$"), ("Verdura", r"^Cebollas$")]),
    ("Patatas", 2.297, [("Verdura", r"^Patatas$")]),
    ("Legumbres", 0.552, [("Legumbres", r"^Lenteja|^Garbanzo|^Alubia")]),
    ("Verdura congelada", 0.668, [("Fruta y verdura", r"^Judía verde|^Espinaca (picada|en porciones)")]),
    ("Patatas fritas y tomate frito", 4.96, [("Patatas fritas y snacks", r"^Patatas fritas"),
                                            ("Tomate", r"^Tomate frito")]),
    ("Azúcar", 0.419, [("Azúcar y edulcorante", r"^Azúcar blanco")]),
    ("Mermelada y miel", 0.867, [("Mermelada y miel", r"^Mermelada|^Miel")]),
    ("Chocolate y cacao", 3.401, [("Chocolate", r"^Chocolate con leche"),
                                  ("Cacao soluble y chocolate a la taza", r"^Cacao")]),
    ("Helados", 1.612, [("Helados", r"Helado|Bombón|Cono")]),
    ("Golosinas y otros dulces", 1.801, [("Golosinas", r"."), ("Chicles y caramelos", r".")]),
    ("Platos preparados", 8.171, [("Pizzas", r"^Pizza"), ("Platos preparados calientes", r"Tortilla")]),
    ("Alimentación infantil", 0.764, [("Alimentación infantil", r"Tarrito|Papilla|Puré")]),
    ("Salsas y condimentos", 2.568, [("Mayonesa, ketchup y mostaza", r"^Mayonesa|^Ketchup"),
                                     ("Aceite, vinagre y sal", r"^Sal |^Vinagre")]),
    ("Especias", 0.743, [("Especias", r"^Pimienta|^Orégano|^Pimentón")]),
    ("Caldos y otros alimentos", 0.651, [("Sopa y caldo", r"^Caldo")]),
    ("Zumos", 1.283, [("Naranja", r"^Zumo pura naranja|^Zumo de naranja")]),
    ("Café", 4.555, [("Café molido y en grano", r"^Café molido")]),
    ("Té e infusiones", 0.856, [("Té e infusiones", r"^Té|^Manzanilla")]),
    ("Agua", 3.014, [("Agua", r"^Agua mineral")]),
    ("Refrescos", 4.561, [("Refresco de cola", r"Cola"), ("Refresco de naranja y de limón", r".")]),
    ("Otras bebidas sin alcohol", 0.589, [("Isotónico y energético", r".")]),
    ("Bebidas espirituosas", 3.719, [("Licores", r"^Ron|^Ginebra|^Whisky|^Brandy")]),
    ("Vino", 4.388, [("Vino tinto", r"."), ("Vino blanco", r".")]),
    ("Cerveza", 6.282, [("Cerveza", r"^Cerveza")]),
    ("Otras bebidas con alcohol", 0.461, [("Sidra y cava", r".")]),
    ("Limpieza del hogar", 6.284, [("Detergente y suavizante ropa", r"^Detergente.*líquido"),
                                   ("Limpieza vajilla", r"^Lavavajillas.*(concentrado|gel|líquido)"),
                                   ("Lejía y líquidos fuertes", r"^Lejía"),
                                   ("Limpiahogar y friegasuelos", r"^Friegasuelos")]),
    ("Papel y otros artículos del hogar", 2.441, [("Papel higiénico y celulosa", r"^Papel higiénico"),
                                                  ("Pilas y bolsas de basura", r"^Bolsas")]),
    ("Higiene y cuidado personal", 16.549, [("Gel y jabón de manos", r"^Gel"),
                                            ("Champú", r"^Champú"),
                                            ("Higiene bucal", r"^Pasta|^Dentífrico"),
                                            ("Desodorante", r"^Desodorante"),
                                            ("Higiene íntima", r"^Compresa|^Salvaslip|^Tampón"),
                                            ("Toallitas y pañales", r"^Pañal")]),
    ("Mascotas", 4.373, [("Perro", r"Pienso|Comida"), ("Gato", r"Pienso|Comida")]),
]

# (definición, subcategoría, patrón del nombre, opciones). Opciones: "envase" = tamaño que debe
# tener (kg, l o ud) si existe; "cantidad" = cantidad fija si el producto se vende por piezas.
OCU = [
    ("Leche entera UHT, 1 l", "Leche y bebidas vegetales", r"^Leche entera", {"envase": 1}),
    ("Leche semidesnatada UHT, 1 l", "Leche y bebidas vegetales", r"^Leche semidesnatada", {"envase": 1}),
    ("Bebida de arroz, 1 l", "Leche y bebidas vegetales", r"^Bebida de arroz", {"envase": 1}),
    ("Huevos M, docena", "Huevos", r"^Huevos medianos M", {"envase": 12}),
    ("Yogur natural", "Yogures naturales y sabores", r"^Yogur natural", {}),
    ("Mantequilla", "Mantequilla y margarina", r"^Mantequilla", {}),
    ("Queso en lonchas", "Queso lonchas, rallado y en porciones", r"^Queso lonchas", {}),
    ("Jamón cocido en lonchas", "Aves y jamón cocido", r"^Jamón cocido", {}),
    ("Chorizo", "Embutido curado", r"^Chorizo", {}),
    ("Pan de molde blanco", "Pan de molde y otras especialidades", r"^Pan de molde blanco", {}),
    ("Barra de pan", "Pan de horno", r"^Barra de pan$", {}),
    ("Galletas María", "Galletas", r"^Galletas María", {}),
    ("Cereales copos de maíz", "Cereales", r"^Cereales copos de maíz", {}),
    ("Arroz redondo, 1 kg", "Arroz", r"^Arroz redondo", {"envase": 1}),
    ("Macarrones, 1 kg", "Pasta y fideos", r"^Macarr", {"envase": 1}),
    ("Lentejas", "Legumbres", r"^Lenteja", {}),
    ("Garbanzos", "Legumbres", r"^Garbanzo", {}),
    ("Harina de trigo, 1 kg", "Harina y preparado repostería", r"^Harina de trigo", {"envase": 1}),
    ("Azúcar blanco, 1 kg", "Azúcar y edulcorante", r"^Azúcar blanco", {"envase": 1}),
    ("Aceite de oliva virgen extra, 1 l", "Aceite, vinagre y sal", r"^Aceite de oliva virgen extra", {"envase": 1}),
    ("Aceite de girasol, 1 l", "Aceite, vinagre y sal", r"^Aceite de girasol", {"envase": 1}),
    ("Sal fina, 1 kg", "Aceite, vinagre y sal", r"^Sal fina", {"envase": 1}),
    ("Tomate triturado", "Tomate", r"^Tomate triturado", {}),
    ("Atún claro en aceite", "Atún y otras conservas de pescado", r"^Atún claro en aceite", {}),
    ("Sardinas en lata", "Atún y otras conservas de pescado", r"^Sardina", {}),
    ("Mayonesa", "Mayonesa, ketchup y mostaza", r"^Mayonesa", {}),
    ("Café molido mezcla", "Café molido y en grano", r"^Café molido.*mezcla", {}),
    ("Cacao soluble", "Cacao soluble y chocolate a la taza", r"^Cacao", {}),
    ("Chocolate con leche, tableta", "Chocolate", r"^Chocolate con leche", {}),
    ("Mermelada de fresa", "Mermelada y miel", r"^Mermelada de fresa", {}),
    ("Zumo de naranja, 1 l", "Naranja", r"^Zumo pura naranja|^Zumo de naranja", {"envase": 1}),
    ("Agua mineral", "Agua", r"^Agua mineral", {}),
    ("Refresco de cola", "Refresco de cola", r"Cola", {}),
    ("Cerveza", "Cerveza", r"^Cerveza", {}),
    ("Vino tinto", "Vino tinto", r".", {}),
    ("Pechuga de pollo", "Aves y pollo", r"^Pechuga", {}),
    ("Carne picada", "Hamburguesas y picadas", r"picada", {}),
    ("Lomo de cerdo", "Cerdo", r"^Lomo", {}),
    ("Merluza congelada", "Pescado", r"merluza", {}),
    ("Plátano de Canarias, 1 kg", "Fruta", r"^Plátano de Canarias", {"cantidad": 1}),
    ("Manzana golden", "Fruta", r"^Manzanas? Golden", {}),
    ("Naranjas", "Fruta", r"^Naranja", {}),
    ("Patatas", "Verdura", r"^Patatas$", {}),
    ("Cebollas", "Verdura", r"^Cebollas$", {}),
    ("Tomates, 1 kg", "Verdura", r"^Tomates? (pera|ensalada)", {"cantidad": 1}),
    ("Lechuga", "Lechuga y ensalada preparada", r"^Lechuga", {}),
    ("Zanahorias", "Verdura", r"^Zanahorias?$", {}),
    ("Detergente para ropa", "Detergente y suavizante ropa", r"^Detergente.*líquido", {}),
    ("Lavavajillas a mano", "Limpieza vajilla", r"^Lavavajillas.*(concentrado|gel|líquido)", {}),
    ("Lejía", "Lejía y líquidos fuertes", r"^Lejía", {}),
    ("Papel higiénico", "Papel higiénico y celulosa", r"^Papel higiénico", {}),
    ("Servilletas de papel", "Papel higiénico y celulosa", r"^Servilleta", {}),
    ("Gel de ducha", "Gel y jabón de manos", r"^Gel", {}),
    ("Champú", "Champú", r"^Champú", {}),
    ("Pasta de dientes", "Higiene bucal", r"^Pasta|^Dentífrico", {}),
]


def candidates(productos: pd.DataFrame, precios: pd.DataFrame, first_day: str) -> pd.DataFrame:
    """Productos a la venta el primer día y hoy, con su precio por kg/l/ud y tamaño ese día."""
    start = precios[precios["fecha_desde"] == first_day][
        ["id_producto", "precio", "precio_referencia", "cantidad_unidad", "formato_cantidad"]]
    ok = productos[productos["activo"] & (productos["primera_fecha"] == first_day)]
    return ok.merge(start, on="id_producto")


def cheapest(cands: pd.DataFrame, subcat: str, pattern: str,
             envase: float | None = None) -> pd.Series | None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        found = cands["producto"].str.contains(pattern, case=False, regex=True, na=False)
    m = cands[(cands["subcategoria"] == subcat) & found
              & (cands["precio_referencia"] > 0) & (cands["cantidad_unidad"] > 0)]
    if envase is not None and (m["cantidad_unidad"] == envase).any():
        m = m[m["cantidad_unidad"] == envase]
    if m.empty:
        return None
    return m.sort_values(["precio_referencia", "precio"]).iloc[0]


def main() -> None:
    productos = pd.read_csv(DATA / "productos.csv", dtype={"id_producto": str})
    precios = pd.read_csv(DATA / "precios.csv", dtype={"id_producto": str})
    first_day = pd.read_csv(DATA / "capturas.csv")["fecha"].min()
    productos["activo"] = productos["activo"].astype(str).str.lower() == "true"
    cands = candidates(productos, precios, first_day)

    rows, missing, chosen = [], [], []
    for partida, weight, options in INE:
        picks = [p for p in (cheapest(cands, s, pat) for s, pat in options) if p is not None]
        if picks:
            chosen.append((partida, weight, picks))
        else:
            missing.append(("IPC (INE)", partida))
    total_w = sum(w for _, w, _ in chosen)  # el 100 % se reparte entre las partidas cubiertas
    for partida, weight, picks in chosen:
        euros = TOTAL_INE * weight / total_w / len(picks)
        for p in picks:
            rows.append({"cesta": "IPC (INE)", "grupo": partida, "peso": round(weight / total_w, 6),
                         "id_producto": p["id_producto"], "producto": p["producto"],
                         "cantidad": round(euros / p["precio_referencia"], 6),
                         "unidad": p["formato_cantidad"]})
    for definicion, subcat, pattern, opts in OCU:
        p = cheapest(cands, subcat, pattern, opts.get("envase"))
        if p is None:
            missing.append(("Estilo OCU", definicion))
            continue
        rows.append({"cesta": "Estilo OCU", "grupo": definicion, "peso": None,
                     "id_producto": p["id_producto"], "producto": p["producto"],
                     "cantidad": opts.get("cantidad", round(p["precio"] / p["precio_referencia"], 6)),
                     "unidad": p["formato_cantidad"]})

    out = pd.DataFrame(rows)
    # Clave única por línea de cesta (un producto puede estar en las dos cestas)
    out.insert(0, "clave", out["cesta"].map({"IPC (INE)": "INE", "Estilo OCU": "OCU"})
               + "-" + out.groupby("cesta").cumcount().add(1).astype(str).str.zfill(3))
    out.to_csv(DATA / "cestas.csv", index=False, encoding="utf-8", lineterminator="\n")
    for cesta, g in out.groupby("cesta"):
        print(f"{cesta}: {len(g)} productos")
    if missing:
        print("Sin producto que encaje:", missing, file=sys.stderr)


if __name__ == "__main__":
    main()
