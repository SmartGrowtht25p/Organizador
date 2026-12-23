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
| 2026-12-15, Mavic 3M, 80 m (3 bloques) | `D:\Mapas\2. Pircas`: `NDVI (4/5/6).tif`, `result (5/6/7).tif`, `dsm (3/4/5).tif` | Cuarteles aprobados. **Nogal: ronda 1 de correcciones aplicada** (10.341 árboles, 865 faltas); Charly sigue revisando. **Vid frenada** (falta metros lineales en el código general) |

## Qué se hizo
- 21/12: estructura creada con `scripts/nuevo_vuelo.sh`, yaml completos.
- 21/12: TIF revisados: EPSG:4326, NDVI 3,8 cm, RGB 2,2 cm, DSM 4,5 cm, NDVI calibrado. NDVI, RGB y DSM coinciden dentro de cada bloque.
- 21/12: RTK: centro con RTK (referencia), norte con caída de RTK a mitad del vuelo, suroeste sin RTK. El norte estaba corrido ~4,7 m: corregido con VRT en `D:\Mapas\2. Pircas\corregido_rtk\` (+1,5 m E, +4,5 m N; queda ~19 cm). El suroeste no se puede corregir (no se pisa con nada).
- 22/12: cuarteles propuestos sobre el RGB: nogal 10 (39,80 ha), vid 12 (41,64 ha), 3 zonas excluidas (X). N6 es el `LímitesCuarteles.shp` de Charly. Detalle en `notas.md`.
- 22/12: Charly corrigió los cuarteles en QGIS (unió N1+N2, agregó un nogal de 1,01 ha, borró 2 que no eran vid). Los del norte se corrieron +1,5 E / +4,5 N (los editó sobre el RGB del norte sin corregir). Aprobados en `limites/cuarteles.gpkg`: **nogal 10 cuarteles, 41,63 ha; vid 10 cuarteles, 39,04 ha**. Renumerados de corrido (número de la revisión en `cuartel_revision`).
- 22/12: nogal procesado sobre el mosaico centro + norte corregido (`D:\Mapas\2. Pircas\corregido_rtk\mosaico_nogal_*.vrt`): **10.070 árboles, 435 faltas (4,1 %)**. Visor: "Visor nogal Pircas" (artifact privado) https://claude.ai/artifact/HZd4dk2us1uJ8JNdcRshWP
- 23/12: aplicadas 920 de 925 correcciones de Charly (ronda 1, revisión parcial): **10.341 árboles, 865 faltas (7,7 %)**. Arreglado un error del script general que se caía con árboles agregados a mano. Agregada al QGIS la capa "A revisar" con 615 puntos sospechosos (sobre todo huecos en hileras de los cuarteles 3, 5 y 6). El visor **no** se actualizó todavía: se espera el OK de Charly.
- 22/12: vid frenada: metros lineales / fallas / % ocupación no existen en `procesar_vid.py`, y vid en 2 bloques necesita correr por bloque. Avisado a Charly; va al chat general (anotado en `TRASPASO.md`).

## Decisiones
- Una carpeta por cultivo (`vista_flores_nogal` / `vista_flores_vid`), porque los scripts toman todos los cuarteles de `limites/cuarteles.gpkg`.
- Referencia de posición: bloque centro (RTK todo el vuelo). Norte corregido por VRT; suroeste sin corregir (sin RTK y sin superposición).
- Cuarteles ralos se analizan igual (Charly, 22/12).
- El visor de nogal se rearma recién con el OK final de Charly al conteo (23/12).
- Para editar cuarteles en QGIS: cargar los VRT de `corregido_rtk\`, no `result (7).tif` (si no, quedan corridos 4,7 m).

## Pendiente, en orden
1. ~~Revisar los TIF y corregir el corrimiento del norte~~ (hecho el 21/12). Usar los VRT del norte, no los TIF.
2. ~~Cuarteles~~ (aprobados el 22/12).
3. Nogal: Charly termina la revisión en `revision_qgis.qgz` (capa "A revisar"; en C1 hay 3 faltas suyas con árbol contado al lado: sumar "quitar árbol"; C9 sin revisar). Con su OK: reprocesar, armar el visor y republicar (mismo link). Antes: cuartel 5 (árboles sin marcar, hileras en diagonal), cuartel 6 (marco girado 5 × 7 m), cuarteles 7–9 (casi sin faltas con mucho suelo). Charly lo corrige en `revision_qgis.qgz` (armado el 22/12 sobre el mosaico corregido) y se vuelve a correr + republicar el visor.
4. Vid: Charly lo habla en el chat general (hay espaldero y también **parral**: en parral interesa la canopia completa del cuartel, no hileras). En el chat general, programar metros lineales / fallas / % ocupación y la corrida por bloque. Después correr vid (suroeste y centro) y armar el visor.
5. Entrega al cliente.
