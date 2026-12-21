# Simplot · Cuartel 9 (pivot de papa)

- Vuelo 1: 70 DDP → **se entrega solo al cliente apenas se procesa**.
- Vuelo 2: 120 DDP → se suma al mismo visor del pivot (comparación 70→120).
- El vuelo 2 vino corrido ~2,1 m E / 3,0 m N respecto del 1: siempre chequear registro antes de comparar fechas.
- Rásters originales (NDVI (n).tif, result (n).tif): en Drive / `D:\Mapas\Simplot`, no en git.
- Script: `scripts/procesar_papa_pivot.py` (todavía con rutas y umbrales del cuartel 9; falta generalizarlo a `src/sgmapeos/` y leer `config/cultivos/papa.yaml`).
- Visor: `plantillas/visor_papa/index.html` + `03_analisis/datos.json` (las imágenes del visor se regeneran con el script).

## Pendiente
- Franjas con cultivo que el enmascarado toma como huella de rueda / camino. Marcarlas en QGIS en `correcciones.gpkg` (polígonos, atributo `tipo = es_cultivo`) y ajustar la máscara.
