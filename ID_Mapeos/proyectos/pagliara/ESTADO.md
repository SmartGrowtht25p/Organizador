# Pagliara — estado del cliente

**Cultivo:** vid. **Finca:** Pagliara (13 cuarteles, 60,47 ha; perímetro 62,95 ha).
**Producto:** NDVI sin interfilar por cuartel y por hilera.

## Vuelos
| Vuelo | Datos (fuera de git) | Estado |
|---|---|---|
| 2026-03-04, Mavic 3M | Drive `Nere\3. Viñedos\2. Pagliara`: `NDVI (1).tif`, `result.tif`, `dsm.tif` | Procesado, visor armado |

## Qué se hizo
- Cuarteles oficiales en `pagliara/limites/cuarteles.gpkg` (desde `LimitesFinca.shp`, id 1–13), verificados sobre el RGB.
- Corrida con `scripts/procesar_vid.py` y visor con `scripts/exportar_visor.py`.
- Visor publicado en la cuenta vieja: "Visor NDVI Pagliara" (privado).
- Detalle de los datos en el `notas.md` del vuelo.

## Pendiente
1. Validar el camino largo de vid contra `Hileras.shp`, `Metroslineales.shp` y `Metrosreales.shp` (digitalizados a mano).
2. Usar el DSM para separar vid de maleza (`usar_altura_dsm` en `vid.yaml`, hoy en false).
3. Armar la entrega al cliente.
