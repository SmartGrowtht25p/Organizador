# Traspaso I+D Mapeos — estado al 21/12/2026

Para el Claude Code que sigue con esto. Leé primero `CLAUDE.md` (incluye la forma de trabajo: un chat por cliente) y `README.md`
(reglas, estructura, comandos). Acá está **qué se hizo, dónde quedó y qué falta**.

## Dónde está todo

| Qué | Dónde |
|---|---|
| Repo | `github.com/SmartGrowtht25p/Organizador`, carpeta `ID_Mapeos/` |
| Copia local en la PC | `C:\Users\Charly Motta\Documents\Organizador\ID_Mapeos` (con `.venv`) |
| Rama de trabajo | `main` (la rama `claude/zealous-bell-s4c8x0` se mergeó con el PR #2 el 21/12/2026). Todos los chats trabajan sobre `main`. |
| Ortomosaicos (no van a git) | `D:\Mapas\Presidente` (nogal), `D:\Mapas\Simplot` (papa), carpeta de Drive `Nere\3. Viñedos\...` (vid) |

## Estado por cliente

Cada cliente tiene su `proyectos/<cliente>/ESTADO.md`: `presidente` (nogal), `simplot` (papa), `pagliara` y `finca_bandini` (vid), `pircas` (nogal y vid, desde el 21/12).

## Lo que está hecho

**Base (en `main`)**
- Librería `src/sgmapeos/` con config por capas: cultivo → finca → proyecto (`config/cultivos/*.yaml`).
- Estructura `proyectos/<cliente>/<finca>/vuelos/<fecha>_<sensor>/` y `scripts/nuevo_vuelo.sh`.

**Vid — NDVI sin interfilar (en `main`)**
- `scripts/procesar_vid.py`: camino corto. Primero propone y revisa cuarteles (por callejones si no hay límites, exporta KMZ),
  frena; con `--aprobar-cuarteles` guarda `limites/cuarteles.gpkg` y analiza.
- `scripts/exportar_visor.py` + `plantillas/visor/`: visor HTML (capas, histogramas, NDVI por hilera, recortes de control).
- Probado con **Finca Bandini** (2025-10-16) y **Pagliara** (2026-03-04, 13 cuarteles, 60,47 ha).

**Papa — pivot Simplot cuartel 9 (en `main`)**
- `scripts/procesar_papa_pivot.py` + plantilla de visor. Compara vuelos de 70 y 120 días.
- Clases chica/mediana/grande por NDVI medio en ventanas de 2,5 m. Corrige el corrimiento entre vuelos (~2,1 m E, 3 m N) y saca las huellas del pivot y el tractor (6,7 ha de 48,6 ha).
- Hallazgo: solo el 37 % de lo chico a 70 días sigue chico a 120 (casi azar).

**Nogal — Presidente, Altamira Alta, vuelo 2026-01-27 (en `main`)**
- `scripts/procesar_nogal.py` (NDVI + RGB + **DSM**; altura = DSM − terreno), `scripts/exportar_visor_nogal.py`.
- Revisión en QGIS: `scripts/qgis/proyecto_nogal.py` arma `revision_qgis.qgz`; las correcciones (agregar/quitar árbol o falta) se guardan en `correcciones.gpkg` y se aplican en cada corrida. La guía está en el README.
- Método nuevo (commit `dc04628`): cada posición del marco dentro de un hueco es árbol (copa de 1,5 m o más), árbol chico/replante (0,3 m o más y NDVI de 0,2 o más) o falta. En el cuartel 1 coincide un 81 % con la revisión manual (antes, un 4 %).
  `scripts/evaluar_nogal.py` mide ese acierto.
- Comando en `proyectos/presidente/altamira_alta/vuelos/2026-01-27_mavic3m/notas.md`.

## Estado de la PC (revisado el 21/12/2026)

- El arreglo del punto de corrección sin tipo ya está commiteado en la rama (`c5008c3`). No queda nada sin commitear.
- `correcciones.gpkg` y `limites/cuarteles.gpkg` de Altamira Alta **no tenían ediciones nuevas**: siguen como en `0ed8eee`.
  El punto sin tipo (E 481276, N 6259870) sigue ahí; con el arreglo, el proceso lo avisa y lo ignora en vez de cortar.
- Superposiciones medidas hoy en `cuarteles.gpkg`: 8–9 **1.153 m²**, 9–10 **322 m²**, 8–10 137 m², 6–8 26 m², 6–7 5 m². (1–2 y 2–5 ya no aparecen.)
- `sgmapeos` no está instalado en el `.venv`: los scripts lo encuentran solos (agregan `src/` al path). Para importarlo a mano: `PYTHONPATH=src`.
- Copia del visor viejo de nogal en `D:\Mapas\Presidente\visor_nogal` (fuera del repo, está bien así).

## Pendiente, en orden

1. ~~Commitear el arreglo del punto sin tipo~~ (hecho, `c5008c3`).
2. Nogal: en `revision_qgis.qgz`, asignar tipo al punto sin tipo (E 481276, N 6259870, "agregar árbol") o borrarlo, y corregir
   con enganche la superposición de los **cuarteles 8 y 9 (1.153 m²)** y **9–10 (322 m²)**, más las chicas entre 6, 7, 8 y 10.
3. Volver a correr `procesar_nogal.py` completo (con QGIS cerrado), regenerar el visor de nogal y commitear las salidas.
4. Revisar los **22 árboles nuevos del cuartel 1** (`origen = marco` en `arboles.gpkg`) y terminar la revisión del cuartel 2.
5. Nogal, el 19 % que falta en el cuartel 1: faltas en cabeceras, hilera de borde no detectada, replantes de menos de 0,3 m.
   Cuartel 4: el marco medido es de 4,15 m (el resto, ~4,95 m); confirmarlo con el cliente.
6. Papa: decidir si se fijan cortes de NDVI para las próximas temporadas (recomendado) o se sigue con terciles.
7. Después: vid camino largo / `usar_altura_dsm`, entrega al cliente con contraseña, mapa de volumen × vigor (nogal).
8. ~~Mergear la rama a `main`~~ (hecho, PR #2, 21/12/2026).
9. **Pedido del chat de Pircas (22/12):** vid camino largo — metros lineales, fallas y % de ocupación por cuartel (se vendió) — y que
   `procesar_vid.py` aguante cuarteles en varios bloques (como nogal: omitir los que caen fuera del vuelo). Pircas tiene la vid en 2 bloques
   a 1 km (suroeste y centro). Afecta a todos los clientes de vid.
10. **Chat de Pircas (23/12), ya hecho en código general:** `procesar_nogal.py` (mapas de NDVI/vigor por árbol) y
   `exportar_visor_nogal.py` se caían con `IndexError` cuando el último árbol agregado a mano no tiene copa en el ráster; ahora la
   tabla se dimensiona con el id más alto. Afecta a todos los clientes de nogal (solo arregla, no cambia números).
   En Windows, correr con `PYTHONIOENCODING=utf-8` (si no, se cae al imprimir "−" en el log de correcciones).
11. **Conteo de nogal por marco + zona de búsqueda (pedido de Charly, 23/12): hecho en el código general.** Es el método por
   defecto (`src/sgmapeos/segmentacion/marco.py`, `nogal.py`, `config/cultivos/nogal.yaml`; explicado en `metodos/nogal_conteo_volumen.md`).
   Contra la revisión manual (7 cuarteles): árboles encontrados 96,0 → 97,8 %; faltas encontradas 33,7 → 74,6 %.
   **Cambia los números de todos los clientes de nogal al volver a correr** (las correcciones se siguen aplicando):
   - Pircas: el cuartel 1 tiene dos marcos (~3,7 y ~4,95 m; se unió N1 con N2) y el 5 tenía mal la dirección de las hileras
     (75° en vez de 170°): volver a correr antes de seguir revisando esos dos.
   - Presidente: volver a correr; de las 134 altas a mano la mayoría sale sola ahora. En el cuartel 4 (copas cerradas) da ~220 árboles más:
     confirmar antes el marco con el cliente (mide 4,15 m y el resto 4,95 m).
   Falta: pasar `notebooks/chequeo_conteo_nogal.py` (puntos "a revisar") a `src/` y sumarlo al proyecto QGIS.

12. **Vid en parral (propuesta, 23/12; falta el OK de Charly, sin programar).** No se cuentan plantas (hay puntos con dos vides) ni hileras:
   se mide **% de superficie cubierta** por cuartel (ha cubiertas / ha del cuartel), mapa de huecos y NDVI solo del techo del parral.
   Prueba rápida en Pircas vid, cuarteles 6 y 8 (parecen parral; confirmarlo con Charly): con NDVI > 0,4 solo, 84 y 89 % "cubierto" (es el pasto
   de abajo); con NDVI + altura > 1,2 m, ~25 y ~22 %, y casi no cambia entre 1,0 y 1,5 m de corte. O sea: **el DSM es obligatorio en parral**.

## Visores publicados (privados de la cuenta anterior)

Visor NDVI viñedo (Bandini), Visor NDVI Pagliara, Visor NDVI papa · Cuartel 9 y visor inicial de nogal (9/12).
Con la cuenta nueva no se ven. O se comparten desde la cuenta vieja, o se regeneran con los `exportar_visor*.py`.
