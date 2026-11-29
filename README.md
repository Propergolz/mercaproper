# mercaproper

Histórico diario y ligero de los precios de Mercadona en **Valencia (CP 46001)**, con un
informe de Power BI que se alimenta directamente de este repo.

Es la continuación de
[mercadona-price-history](https://github.com/Propergolz/mercadona-price-history), que guardaba
la foto completa de 5 provincias cada día (más de 2 GB). Aquí solo se guarda **cuándo cambia
cada precio**, y todo el dataset ocupa unos pocos MB.

## Cómo funciona

1. Un GitHub Action (`.github/workflows/captura-diaria.yml`) se ejecuta cada día a las
   05:00 UTC (06:00 en Madrid en invierno, 07:00 en verano).
2. `scripts/capturar.py` descarga el catálogo completo de la tienda online para el CP 46001.
3. Compara cada producto con su último tramo de precio: si nada ha cambiado, alarga el tramo
   un día; si algo cambia, abre un tramo nuevo.
4. Recalcula las tablas derivadas (catálogo y cambios), actualiza el IPC del INE y hace
   commit de `data/*.csv`.

Si un día salen menos del 85 % de los productos del día anterior, la captura se aborta sin
guardar nada, para no registrar bajas falsas. Si el Action falla, GitHub te avisa por email.

## Datos (`data/`)

| Fichero | Una fila por | Para qué |
|---|---|---|
| `precios.csv` | tramo de precio de un producto (`fecha_desde`–`fecha_hasta`) | Fuente principal. Precio, precio por kg/l, cantidad y formato |
| `productos.csv` | producto | Nombre, marca, categoría, subcategoría, unidad de venta, si es marca propia o de peso variable, precio actual |
| `capturas.csv` | día capturado | Control: qué días hay datos y cuántos productos |
| `catalogo.csv` | periodo continuo de un producto en el catálogo | Altas y bajas (`alta_inicial` = ya estaba el primer día) |
| `cambios.csv` | cambio de precio o de cantidad | Subidas, bajadas, reduflación, tipo de bajada, días con el precio anterior |
| `ipc.csv` | mes y ámbito | IPC de alimentos y bebidas no alcohólicas (INE), nacional y Comunitat Valenciana |
| `cestas.csv` | producto de cada cesta | Dos cestas fijas: **IPC (INE)** (pesos oficiales del gasto, 100 € el primer día) y **Estilo OCU** (un envase del más barato de cada tipo). Se crean con `tools/crear_cestas.py` |
| `cesta_diaria.csv` | línea de cesta y día | Coste diario: cantidad fija × precio por kg, l o ud de ese día |

`precios.csv`, `capturas.csv`, `productos.csv` y `cestas.csv` son la fuente. `catalogo.csv`, `cambios.csv` y
`cesta_diaria.csv` se regeneran enteros en cada captura.

### Definiciones

- **Peso variable**: productos que se venden a peso (fruta, carne, pescado). La bandeja pesa
  distinto cada día, así que en ellos se compara el **precio por kg**, no el de la bandeja.
- **Reduflación**: baja la cantidad del envase (mismo formato) y sube más de un 1 % el precio
  por kg/l.
- **Rebaja temporal**: bajada tras la que el precio vuelve a estar igual o por encima del
  anterior en 30 días o menos. **Bajada consolidada**: no vuelve en 30 días.
  **En observación**: aún no han pasado 30 días.
- **Marca propia**: Hacendado, Deliplus, Bosque Verde, Compy y Solcare.

## Informe de Power BI (`powerbi/`)

Es un proyecto **PBIP**: abre `powerbi/Mercaproper.pbip` con Power BI Desktop. Lee los CSV
desde `raw.githubusercontent.com`, así que en Power BI Service puedes programar la
actualización diaria (por ejemplo a las 09:00) sin gateway.

Páginas, pensadas para quien no es experto: Resumen, Categorías, Rankings (al pasar el ratón
por un producto sale la evolución de su precio), Evolución por producto (con foto), Cesta de
la compra, Cuándo cambian los precios, Marca propia, Reduflación y rebajas, Catálogo y
Mercadona frente al IPC.

Estilo: kit de marca de Ayuda Excel (tema `AyudaExcel.json`): fondo crema, verdes y una gota de
mostaza, Montserrat en titulares y Lato en el texto. Barra lateral verde con el logo y un
botón por página (en Desktop, Ctrl + clic; en Power BI Service, clic normal).

**Índice de precios**: media geométrica de (precio final / precio inicial) de los productos
presentes el primer y el último día del periodo elegido, ×100. Es el mismo método que usa el
INE dentro de cada agregado elemental.

Navegación: barra lateral verde con el logo arriba a la izquierda y un botón por página
(en Desktop, Ctrl + clic; en Power BI Service, clic normal).

El informe se genera con `python tools/generar_pbip.py` (cierra Power BI Desktop antes). Si
cambias algo a mano en Desktop, dilo antes de volver a generarlo: el generador sobrescribe
`powerbi/` y hay que pasar esos cambios al código.

### Las dos cestas

- **IPC (INE)**: una partida por cada tipo de gasto del IPC que se compra en un supermercado
  (alimentación, bebidas, limpieza, papel, higiene y mascotas) con las ponderaciones oficiales
  de 2026 (INE, tabla 76159). Cada partida se representa con el producto de Mercadona más
  barato por kilo, litro o unidad que encaja. Las cantidades hacen que el primer día cada
  partida pese lo mismo que en el IPC, sobre un total de 100 €.
- **Estilo OCU**: la OCU no publica la lista de su cesta (es contenido para socios). Se imita
  el criterio de su "cesta económica": un envase del producto más barato que cumple cada
  definición ("1 litro de leche entera UHT", "huevos M, docena"...), con los productos que la
  OCU cita en su estudio de 2026. Es una aproximación propia, no la cesta oficial de la OCU.

Las cantidades no cambian: si un envase trae menos producto, la cesta lo nota porque se valora
con el precio por kilo o litro.

## Uso local

```bash
pip install -r requirements.txt
python scripts/capturar.py              # captura de hoy (repetible: rehace el día)
python scripts/rellenar_marcas.py       # consulta la marca de los productos que no la tienen
python scripts/migrar_historico.py RUTA_REPO_VIEJO   # solo se usó una vez, al crear el repo
```

## Coste

0 €: GitHub Actions en repo público y tu licencia de Power BI.
