# Notas — presidente / altamira_alta / 2026-01-27

- Ortomosaicos en `D:\Mapas\Presidente`: `result.tif` (RGB 2,9 cm), `NDVI.tif` (4,9 cm), `dsm.tif` (5,7 cm). EPSG:4326, se procesa en UTM 19S.
- El vuelo cubre los cuarteles 1–5 de nogal (~70 ha con bordes). El terreno baja ~20 m de oeste a este: la altura de los árboles sale de DSM − terreno, no del DSM solo.
- Vuelo alto: el conteo y la altura salen bien; el volumen de copa es aproximado (ver metodos/nogal_conteo_volumen.md).

- Revisión y correcciones: abrir `revision_qgis.qgz` (en esta carpeta); los puntos van en `correcciones.gpkg`.
- Cuartel 4: midió 4,15 m entre plantas (el resto ~4,95 m). A confirmar el marco real con el cliente.

Comando:

```powershell
python scripts/procesar_nogal.py --ndvi D:\Mapas\Presidente\NDVI.tif --rgb D:\Mapas\Presidente\result.tif --dsm D:\Mapas\Presidente\dsm.tif --salida proyectos\presidente\altamira_alta\vuelos\2026-01-27_mavic3m
```
