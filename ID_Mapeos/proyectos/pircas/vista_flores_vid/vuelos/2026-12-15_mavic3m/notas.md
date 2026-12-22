# Notas — pircas / vista_flores (nogal y vid) / 2026-12-15

Mismo vuelo para las dos carpetas (`vista_flores_nogal` y `vista_flores_vid`): estas notas valen para ambas.

## Datos (carpeta `D:\Mapas\2. Pircas`, NO copiados al repo)
Mavic 3M a 80 m, procesado en DJI Terra (por los nombres de archivo). Son **3 bloques** (3 vuelos), cada uno con NDVI, RGB y DSM:

| Bloque | NDVI | RGB | DSM | Extensión (UTM 19S) | Tamaño |
|---|---|---|---|---|---|
| Norte | `NDVI (6).tif` | `result (7).tif` | `dsm (3).tif` | E 480634–482242, N 6277535–6278260 | 1.608 × 725 m |
| Centro | `NDVI (4).tif` | `result (5).tif` | `dsm (5).tif` | E 480664–482235, N 6276976–6277770 | 1.572 × 795 m |
| Suroeste | `NDVI (5).tif` | `result (6).tif` | `dsm (4).tif` | E 479774–480412, N 6276415–6276990 | 638 × 575 m |

- Todos en **EPSG:4326** (grados), como Pagliara: los scripts los pasan a UTM 19S solos.
- Resolución: NDVI ~3,8 cm, RGB ~2,2 cm (4 bandas RGBA uint8), DSM ~4,5 cm. Compresión DEFLATE, **sin pirámides**
  (leerlos enteros es lento: una pasada de muestreo de los 9 archivos tardó ~5 min).
- NDVI: 1 banda float32, nodata = 0. Percentiles (muestreo):

  | Bloque | mín | p5 | p50 | p95 | máx | % > 0,4 |
  |---|---|---|---|---|---|---|
  | Norte | -0,73 | 0,11 | 0,53 | 0,86 | 0,96 | 62 % |
  | Centro | -0,47 | 0,10 | 0,51 | 0,82 | 1,00 | 64 % |
  | Suroeste | -0,41 | 0,13 | 0,38 | 0,79 | 0,95 | 46 % |

- **Calibración: OK.** El NDVI está en -1…1, el suelo da ~0,1 y la vegetación sana ~0,85: viene de reflectancia
  (DJI Terra con sensor de luz), no de DN. Norte y centro dan el mismo NDVI medio en la zona donde se pisan
  (0,563 vs 0,549, diferencia +0,014): la escala fija sirve para comparar bloques.
- DSM: norte 1.014–1.068 m, centro 1.011–1.066 m, suroeste 1.051–1.090 m (más alto: el terreno sube hacia el oeste).
- Imagen de cuarteles: `WhatsApp Image 2026-12-15 at 08.26.58.jpeg`. **Solo se usa para saber qué cuarteles se excluyen
  (los tachados con X azul).** La división en cuarteles de la imagen no sirve (p. ej. el suroeste son 3 cuarteles y ahí
  aparecen partidos): los límites se dibujan mirando el RGB.

## Coincidencia entre capas
- **Dentro de cada bloque, NDVI, RGB y DSM coinciden**: misma extensión, y el desfase medido (correlación de fase en
  5 parches de 50 m por bloque) es de 0,5–4 cm entre NDVI y RGB (menos de 1 píxel de NDVI) y casi siempre menos de 10 cm
  entre NDVI y DSM (un parche del suroeste dio 21 cm; para alturas de nogal no cambia nada).
- **Entre bloques NO coincidían: el norte estaba corrido ~4,7 m respecto del centro.** Medido en la franja donde se pisan
  (0,94 ha, E 481875–482049, N 6277686–6277762): sin mover, la correlación de NDVI es 0,27; corriendo el norte
  1,5 m al este y 4,5 m al norte sube a 0,92. La altura del DSM, una vez alineados, difiere solo -0,30 m (p10/p90 -0,40/+0,08).

## RTK (lo cuenta Charly, 21/12)
- **Centro: con RTK todo el vuelo.** Se toma como referencia.
- **Norte: con RTK, pero la antena se cayó en algún momento del vuelo** → por eso el corrimiento de ~4,7 m.
- **Suroeste: sin RTK** (la base quedó en el punto del centro y se desconectó al alejarse). Solo GPS: su posición absoluta
  puede estar corrida algunos metros, y no se puede medir porque no se pisa con ningún otro bloque. Para el análisis no
  importa (los cuarteles se dibujan sobre su propio RGB); sí importa al superponer con Google Earth o con vuelos futuros.

## Corrección del norte (21/12)
- VRT en `D:\Mapas\2. Pircas\corregido_rtk\`: `NDVI (6)_corr.vrt`, `result (7)_corr.vrt`, `dsm (3)_corr.vrt`.
  Son archivos de texto que apuntan al TIF original con el origen corrido **+1,5 m E, +4,5 m N** (no copian datos;
  si se mueve la carpeta `2. Pircas`, siguen andando porque la ruta es relativa). **Usar estos VRT en lugar de los TIF del norte.**
- Verificado: en la franja común la correlación pasa a 0,95 y el desfase que queda es ~19 cm (12 cm N, 15 cm E).
- Ojo: el corrimiento se midió solo en la esquina sureste del norte (la única que se pisa con el centro). Si la caída del RTK
  deformó el bloque de forma despareja, otras partes podrían estar corridas distinto: controlarlo al dibujar los cuarteles
  (continuidad de hileras y caminos en el borde norte/centro).

## Otros archivos en `D:\Mapas`
- `LímitesCuarteles.shp` (21/12, EPSG:4326): **1 solo cuartel, 6,15 ha**, E 480684–481398, N 6277578–6277798 (zona de borde entre norte y centro).
  Es el "shp incompleto". `Pircas.qgz`: proyecto QGIS con los 3 NDVI, los 3 RGB y ese shp.

## Cuarteles — propuesta del 22/12 (falta que Charly la apruebe)
- Dibujados a mano sobre el RGB (mosaico a 0,5 m con el norte corregido), con los vértices en el eje de los caminos y
  achicados 2 m hacia adentro. Precisión de ±2 m: el ajuste fino se hace en QGIS.
- La imagen de WhatsApp se usó solo para ubicar los excluidos (escala ~7,2 m por píxel de la imagen) y para saber qué
  zonas se pintaron. La división en cuarteles sale del RGB.
- **Excluidos (X azul):** X1 centro oeste (E 480745–480945, N 6277085–6277350); X2 columna este del centro
  (E 481905–482180, N 6277000–6277625); X3 norte, dos celdas de frutales en diagonal (E 481515–481665, N 6277770–6277945).
- **Nogal N6** = `LímitesCuarteles.shp` de Charly (6,15 ha), corrido +1,5 m E, +4,5 m N como el norte: calza con los
  árboles, lo que confirma la corrección.
- Archivos (en `03_analisis/` de cada carpeta): `cuarteles_propuesta.gpkg` / `.kmz`, `revision_cuarteles.csv`,
  `revision_cuarteles_{finca,centro,norte,sw}.png`.

| Nogal | Bloque | ha | % vegetado | | Vid | Bloque | ha | % vegetado |
|---|---|---|---|---|---|---|---|---|
| N1 | centro | 3,09 | 57 | | V1 | suroeste | 6,57 | 55 |
| N2 | centro | 9,34 | 53 | | V2 | suroeste | 5,83 | 45 |
| N3 | centro | 1,82 | 41 | | V3 | suroeste | 5,70 | 42 |
| N4 | norte | 9,57 | 66 | | V4 | centro | 2,82 | 87 |
| N5 | norte | 2,41 | 71 | | V5 | centro | 2,83 | 82 |
| N6 | norte | 6,15 | 51 | | V6 | centro | 1,87 | 87 |
| N7 | norte | 1,21 | 30 | | V7 | centro | 2,10 | 70 |
| N8 | norte | 0,68 | 25 | | V8 | centro | 1,97 | 92 |
| N9 | norte | 3,20 | 23 | | V9 | centro | 1,87 | 24 |
| N10 | norte | 2,33 | 39 | | V10 | centro | 2,28 | 90 |
| | | | | | V11 | centro | 4,88 | 76 |
| | | | | | V12 | centro | 2,92 | 75 |
| **Total** | | **39,80** | | | **Total** | | **41,64** | |

% vegetado = píxeles con NDVI > 0,4. Los avisos de poca vegetación (N7, N8, N9, V2, V3, V9) son cuarteles ralos de verdad,
no límites mal puestos: N7–N9 tienen mucho suelo entre árboles, y V9 se ve blanquecino en el RGB (¿cubierto o muy seco?).
Sin superposiciones. V11 tiene las hileras E–O (el resto de la vid va N–S).

## Cuarteles aprobados (22/12) → `limites/cuarteles.gpkg` de cada carpeta
- Charly corrigió la propuesta en QGIS (`D:\Mapas\Pircas.qgz`, editando directo `03_analisis/cuarteles_propuesta.gpkg`):
  nogal: unió N1 con N2 y agregó un cuartel nuevo (1,01 ha, al este del centro); vid: borró V7 y V9 (no eran viñedo).
  Cuarteles ralos se dejan igual en el análisis (decisión de Charly).
- **Corrimiento:** ese QGIS tiene el RGB del norte ORIGINAL (`result (7).tif`, sin corregir) arriba del centro. Todos los
  cuarteles del norte quedaron ~5 m al sur (calzados sobre la imagen sin corregir) → se corrieron +1,5 m E, +4,5 m N, igual
  que la imagen. Verificado sobre el mosaico corregido: caen sobre los árboles. Los del centro y suroeste quedan tal cual.
  El cuartel nuevo (franja común norte/centro) calza mejor sin correr: se dejó tal cual.
  **Para editar cuarteles a futuro, cargar en QGIS los VRT de `corregido_rtk\`, no `result (7).tif`.**
- Se renumeraron de corrido (oeste → este, norte → sur). El número que tenían en la revisión queda en el campo `cuartel_revision`.

| Nogal | Bloque | ha | En la revisión |
|---|---|---|---|
| 1 | centro | 12,78 | N2 (+N1) |
| 2 | centro | 2,20 | N3 |
| 3 | centro | 1,01 | nuevo |
| 4 | norte | 9,15 | N4 |
| 5 | norte | 2,36 | N5 |
| 6 | norte | 6,15 | N6 |
| 7 | norte | 1,30 | N7 |
| 8 | norte | 0,76 | N8 |
| 9 | norte | 3,28 | N9 |
| 10 | norte | 2,64 | N10 |
| **Total** | | **41,63** | |

| Vid | Bloque | ha | En la revisión |
|---|---|---|---|
| 1 | suroeste | 7,19 | V1 |
| 2 | suroeste | 6,11 | V2 |
| 3 | suroeste | 5,91 | V3 |
| 4 | centro | 2,94 | V4 |
| 5 | centro | 2,74 | V5 |
| 6 | centro | 1,99 | V6 |
| 7 | centro | 1,96 | V8 |
| 8 | centro | 2,54 | V10 |
| 9 | centro | 4,75 | V11 |
| 10 | centro | 2,91 | V12 |
| **Total** | | **39,04** | |

- `D:\Mapas\LímitesCuarteles.shp` también cambió el 22/12 (ahora 1 polígono de 15,49 ha sobre N4+N5): no se usa.

## Mosaico para nogal (centro + norte corregido)
`D:\Mapas\2. Pircas\corregido_rtk\mosaico_nogal_{ndvi,rgb,dsm}.vrt`, hechos con el `gdalbuildvrt` de QGIS 3.40.11
(norte corregido abajo, centro arriba: en la franja común manda el centro, que tiene RTK). Verificado: en la franja común
el NDVI del mosaico es igual al del centro.

## Vid — FRENADO el 22/12 (va al chat general)
- `scripts/procesar_vid.py` hoy hace solo el camino corto (NDVI sin interfilar, vigor, tabla por cuartel, hileras).
  **Metros lineales, fallas y % de ocupación no están programados**: `--metros-lineales` corta con "todavía no implementado",
  y `metros_lineales_canopia: false` en `config/cultivos/vid.yaml`. Se le vendió a Pircas.
- Además la vid está en 2 bloques a 1 km (suroeste y centro): juntos a 5 cm (~49.000 × 25.000 px) no entran en memoria, y
  `procesar_vid.py`, a diferencia de nogal, no omite los cuarteles que quedan fuera del ortomosaico. Hay que correrlo por bloque
  (salida separada por bloque) o generalizar el script.

## Memoria
Vid procesa a 5 cm: un bloque grande (norte o centro) ≈ 32.000 × 15.000 px, como Pagliara (anduvo). Toda la finca
junta a 5 cm no entra en memoria (PC de 32 GB); nogal procesa a 20 cm y sí entra.
