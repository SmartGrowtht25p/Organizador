# Presidente — estado del cliente

**Cultivo:** nogal. **Fincas:** Altamira Alta (nogal; la única trabajada), Altamira Baja, Los Árboles (nogal y vid).
**Producto:** conteo de árboles y faltas, tamaño (altura/copa), NDVI por árbol, replantes. Más adelante, volumen × vigor.

## Vuelos
| Vuelo | Datos (fuera de git) | Estado |
|---|---|---|
| Altamira Alta 2026-01-27, Mavic 3M | `D:\Mapas\Presidente`: `result.tif` (RGB 2,9 cm), `NDVI.tif` (4,9 cm), `dsm.tif` (5,7 cm) | En revisión. Cuarteles 1–5 (~70 ha) |

## Qué se hizo
- `scripts/procesar_nogal.py` (NDVI + RGB + DSM; altura = DSM − terreno, porque el terreno baja ~20 m de O a E).
- Primera corrida: 9.097 árboles y 117 faltas. Visor inicial del 9/12 (copia en `D:\Mapas\Presidente\visor_nogal`).
- Revisión en QGIS con `revision_qgis.qgz` (en la carpeta del vuelo). Las correcciones van en `correcciones.gpkg`
  y se aplican en cada corrida. Cada árbol queda marcado `auto`, `manual` o `marco`. La guía está en el README ("Corregir el conteo en QGIS").
- Charly agregó a mano 134 árboles (87 en el cuartel 1, 47 en el 2), casi todos grandes, de ~3,8 m.
  Por eso cambió el método (commit `dc04628`): cada posición del marco dentro de un hueco es árbol (copa de 1,5 m o más),
  árbol chico/replante (0,3 m o más y NDVI de 0,2 o más en un círculo de 0,7 m) o falta (menos de 0,3 m y árboles en las hileras vecinas).
- Acierto en el cuartel 1: **81 %** contra la revisión manual (antes, 4 %). Se mide con `scripts/evaluar_nogal.py`.

## Pendiente, en orden
1. ~~Commitear el arreglo del punto de corrección sin tipo~~ (hecho el 21/12, `c5008c3`; ahora el punto se avisa y se ignora).
2. En QGIS: asignar tipo al punto sin tipo (E 481276, N 6259870, va como "agregar árbol") o borrarlo.
   Corregir con enganche la superposición de los cuarteles **8 y 9 (1.153 m²)** y **9 y 10 (322 m²)**, y las chicas 8–10 (137), 6–8 (26), 6–7 (5). Medido el 21/12; 1–2 y 2–5 ya no se superponen.
3. Volver a correr completo con QGIS cerrado (el comando está en el `notas.md` del vuelo), regenerar el visor (`exportar_visor_nogal.py`) y commitear las salidas.
4. Revisar los **22 árboles nuevos del cuartel 1** (`origen = marco` en `arboles.gpkg`) y terminar la revisión del cuartel 2.
5. El 19 % que falta en el cuartel 1: faltas en cabeceras, la hilera de borde que no se detecta y replantes de menos de 0,3 m.
6. Cuartel 4: el marco medido es de 4,15 m (el resto, ~4,95 m). **Confirmarlo con el cliente.** Si el marco es de 5 m, fijarlo por config.
7. Entrega al cliente (con contraseña) y mapa de volumen × vigor.
