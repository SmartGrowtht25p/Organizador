# Notas — pagliara / pagliara / 2026-03-04

## Datos (carpeta Nere\3. Viñedos\2. Pagliara, NO copiados al repo)
- NDVI: `NDVI (1).tif` — EPSG:4326, ~4.8 cm/px, 24324×25207, 1.31 GB, float32, nodata 0 (+ NaN). Rango -0.30…0.94 (p50 0.36).
- RGB: `result.tif` — EPSG:4326, ~2.9 cm/px, 41291×42790, 4 bandas uint8 (RGBA), 3.03 GB.
- DSM: `dsm.tif` — ~5.7 cm/px (para usar_altura_dsm, pendiente).
- `2Earth.tif` y carpeta `Plaza Paraiso/` son de otra ubicación: no se usan.
- Fecha de vuelo 2026-03-04 tomada de `Análisis_Pagliara.xlsx` (celda "Fecha vuelo").

## Cuarteles
- `limites/cuarteles.gpkg` y `limites/finca.gpkg` convertidos de `LimitesFinca.shp` (QGIS, campo id 1–13).
  Suma 60.47 ha; coinciden con la columna Areaaa del shp. Bordes verificados sobre el RGB: sin corrimiento.
- Existen también `Hileras.shp`, `Metroslineales.shp`, `Metrosreales.shp` (digitalizados a mano) → sirven para validar el camino largo.
