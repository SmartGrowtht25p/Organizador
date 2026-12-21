# Finca Bandini — estado del cliente

**Cultivo:** vid. **Producto:** NDVI sin interfilar por cuartel.
Fue la finca con la que se probó el pipeline de vid.

## Vuelos
| Vuelo | Datos (fuera de git) | Estado |
|---|---|---|
| 2025-10-16, Mavic 3M (100 m) | Carpeta de Drive (TIF no copiados al repo) | Procesado, visor armado |

## Qué se hizo
- La finca no tenía límites: se propusieron los cuarteles automáticamente por callejones (`03_analisis/cuarteles_auto.gpkg` / `.kmz`, `revision_cuarteles.csv`).
- Análisis por cuartel en `03_analisis/tabla_cuarteles.csv` (hileras, distancia ~2,2 m, cobertura de canopia, maleza interfilar, NDVI de canopia vs. sin filtrar) e hileras en `hileras.gpkg`.
- Visor publicado en la cuenta vieja: "Visor NDVI viñedo" (privado).

## Pendiente
1. Confirmar los cuarteles con el cliente y guardarlos como oficiales con `--aprobar-cuarteles`. Así quedan en `finca_bandini/limites/cuarteles.gpkg`.
2. Completar `cliente.yaml`, `finca.yaml` y `proyecto.yaml` (contacto, ubicación, marco, link de Drive).
3. Armar la entrega al cliente.
