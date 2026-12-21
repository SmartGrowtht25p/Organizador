# Simplot — estado del cliente

**Cultivo:** papa bajo pivot. **Lote trabajado:** cuartel 9.
**Producto:** NDVI en clases planta chica / mediana / grande y comparación entre fechas. Más adelante, perfil radial desde el centro del pivot.

## Vuelos
| Vuelo | Datos (fuera de git) | Estado |
|---|---|---|
| Cuartel 9, 70 DDP | `D:\Mapas\Simplot` / Drive (`NDVI (n).tif`, `result (n).tif`) | Procesado. Se entrega solo al cliente apenas se procesa |
| Cuartel 9, 120 DDP | ídem | Procesado y comparado con el de 70 en el mismo visor |

## Qué se hizo
- `scripts/procesar_papa_pivot.py` + `plantillas/visor_papa/`. Salidas en `proyectos/simplot/cuartel9/vuelos/2026-12_mavic3m/` (ver `LEEME.md`).
- Clases por NDVI medio en ventanas de 2,5 m (~2 surcos), no planta por planta: a los 120 días el canopeo está cerrado.
- Cortes elegibles en el visor: terciles por vuelo, cortes del vuelo de 70 aplicados al de 120, o manuales.
- El vuelo de 120 venía corrido ~2,1 m al E y 3 m al N. Se corrigió (medido en 9 puntos). **Siempre chequear el registro antes de comparar fechas.**
- Las huellas de rueda del pivot y del tractor se detectan como líneas finas y largas y se sacan: 6,7 ha de 48,6 ha útiles.
- Resultado: el NDVI medio subió de 0,76 a 0,81. Lo chico bajó del 34 % al 10 % (con el corte de los 70 días).
  Solo el 37 % de lo chico a los 70 días sigue chico a los 120, casi azar. Por sector, el N se quedó (59 % chico) y el SE y el SO crecieron mucho.
- Visor publicado en la cuenta vieja: "Visor NDVI papa · Cuartel 9" (privado).

## Pendiente
1. **Decisión abierta con Charly:** fijar cortes de NDVI para las próximas temporadas (recomendado; papa.yaml ya tiene `cortes_fijos: [0.45, 0.70]`) o seguir con terciles.
2. Franjas con cultivo que el enmascarado toma como huella: marcarlas en QGIS en `correcciones.gpkg` (polígonos, `tipo = es_cultivo`) y ajustar la máscara.
3. Generalizar el script: hoy tiene rutas y umbrales del cuartel 9. Pasarlo a `src/sgmapeos/` y que lea `config/cultivos/papa.yaml`.
4. Perfil radial de NDVI desde el centro del pivot (fallas de riego).
