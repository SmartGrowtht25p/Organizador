# Pircas — estado del cliente

**Razón social:** Pircas SRL. **Ubicación:** Vista Flores, Tunuyán (-33.6444620, -69.1976140).
**Cultivos a analizar:** nogal y vid. La finca tiene otros cultivos que **no** se analizan. Está en parte abandonada; hay riego por goteo solo en algunas zonas.
**Producto:** NDVI por cuartel, mapa de toda la finca y por cuartel.
- Nogal: conteo de árboles, faltas, vigor (NDVI por árbol), tamaño, NDVI y RGB.
- Vid: NDVI sin interfilar, NDVI, metros lineales, % de ocupación y RGB.

**Carpetas:** es una sola finca, pero va en dos carpetas: `vista_flores_nogal/` y `vista_flores_vid/`. Cada script de cultivo
procesa todos los cuarteles de `limites/cuarteles.gpkg`, así que cada cultivo necesita su propio archivo de cuarteles.

## Vuelos
| Vuelo | Datos (fuera de git) | Estado |
|---|---|---|
| 2026-12-15, Mavic 3M, 80 m (3 bloques) | `D:\Mapas\2. Pircas`: `NDVI (4/5/6).tif`, `result (5/6/7).tif`, `dsm (3/4/5).tif` | Cuarteles propuestos (nogal 10 = 39,8 ha, vid 12 = 41,6 ha), esperando aprobación |

## Qué se hizo
- 21/12: estructura creada con `scripts/nuevo_vuelo.sh`, yaml completos.
- 21/12: TIF revisados: EPSG:4326, NDVI 3,8 cm, RGB 2,2 cm, DSM 4,5 cm, NDVI calibrado. NDVI, RGB y DSM coinciden dentro de cada bloque.
- 21/12: RTK: centro con RTK (referencia), norte con caída de RTK a mitad del vuelo, suroeste sin RTK. El norte estaba corrido ~4,7 m: corregido con VRT en `D:\Mapas\2. Pircas\corregido_rtk\` (+1,5 m E, +4,5 m N; queda ~19 cm). El suroeste no se puede corregir (no se pisa con nada).
- 22/12: cuarteles propuestos sobre el RGB: nogal 10 (39,80 ha), vid 12 (41,64 ha), 3 zonas excluidas (X). N6 es el `LímitesCuarteles.shp` de Charly. Detalle en `notas.md`.

## Pendiente, en orden
1. ~~Revisar los TIF y corregir el corrimiento del norte~~ (hecho el 21/12). Usar los VRT del norte, no los TIF.
2. Cuarteles: propuesta lista (`03_analisis/revision_cuarteles_*.png`). Falta que Charly la apruebe y aclare qué pasa con las zonas sin pintar en la imagen de WhatsApp.
3. Correr nogal y vid y armar los visores.
