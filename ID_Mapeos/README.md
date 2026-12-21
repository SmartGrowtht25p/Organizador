# I+D Mapeos — Smart Growth

Carpeta de trabajo para el procesamiento y los reportes de mapeos con dron
(Mavic 3 Multiespectral y Mavic 3 Térmico). Acá viven **el código, la
configuración y los proyectos de cada cliente**. Los datos pesados (fotos
crudas, ortomosaicos) **no** van a git: ver "Datos pesados" abajo.

## Estructura

```
ID_Mapeos/
├── CLAUDE.md               ← contexto para Claude Code (leerlo primero)
├── README.md               ← este archivo
├── config/
│   ├── cultivos/           ← reglas por cultivo: vid.yaml, nogal.yaml, papa.yaml
│   ├── sensores/           ← bandas y parámetros: mavic3m.yaml, mavic3t.yaml
│   └── estilo_reporte.yaml ← paletas NDVI, clases, logos, textos fijos
├── metodos/                ← documentación I+D: cómo se calcula cada producto
├── src/sgmapeos/           ← librería Python reutilizable
│   ├── io/                 ← leer ortomosaicos, recortar por cuartel, reproyectar
│   ├── indices/            ← NDVI, NDRE, GNDVI, etc.
│   ├── segmentacion/       ← canopia vs. interfilar/suelo, detección de árboles
│   ├── zonal/              ← estadísticas por cuartel / árbol / anillo de pivot
│   └── reportes/           ← mapas PNG/PDF, tablas, KML/SHP para el cliente
├── plantillas/
│   └── reporte/            ← plantillas de informe (portada, páginas por cuartel)
├── scripts/
│   └── nuevo_vuelo.sh      ← crea la carpeta de un vuelo nuevo con su proyecto.yaml
├── notebooks/              ← exploración / pruebas (no es producción)
├── datos_prueba/           ← recortes chicos para testear sin bajar todo
└── proyectos/              ← CLIENTES (ver abajo)
```

## Proyectos: un cliente → fincas → vuelos

```
proyectos/
└── <cliente>/
    ├── cliente.yaml                  ← contacto, CUIT, notas comerciales
    └── <finca>/
        ├── finca.yaml                ← cultivo, ubicación, marco de plantación, centro de pivot…
        ├── limites/
        │   ├── finca.gpkg            ← perímetro
        │   └── cuarteles.gpkg        ← UN SOLO archivo con todos los cuarteles (campo "cuartel")
        └── vuelos/
            └── AAAA-MM-DD_<sensor>/  ← ej. 2026-11-20_mavic3m
                ├── proyecto.yaml     ← qué se vendió, qué entregables, estado
                ├── 01_crudos/        ← (fuera de git) fotos del dron, log de vuelo
                ├── 02_ortomosaicos/  ← (fuera de git) salida de DJI Terra / Pix4D / ODM
                ├── 03_analisis/      ← rásters derivados, máscaras, tablas intermedias
                ├── 04_entregables/   ← lo que se le manda al cliente (PDF, PNG, KMZ, XLSX)
                └── notas.md          ← observaciones de campo, problemas, decisiones
```

¿Por qué así?

- **Los cuarteles se dibujan una vez** por finca y se reutilizan en todos los
  vuelos. Si el cliente pide "toda la finca" o "por cuartel" es el mismo
  proceso con o sin el archivo de cuarteles.
- **Los vuelos cuelgan de la finca** → comparar campañas (NDVI 2025 vs 2026)
  es trivial.
- **`proyecto.yaml` define el servicio vendido**, así el mismo pipeline sabe
  qué generar (NDVI solo, + fallas, + metros lineales, + postes…).

## Convenciones

| Cosa | Regla |
|---|---|
| Nombres de carpetas | minúsculas, sin acentos ni espacios: `bodega_los_alamos`, `finca_norte` |
| Fechas | siempre `AAAA-MM-DD` (ordenan bien) |
| Sensor | `mavic3m` (multiespectral) / `mavic3t` (térmico) |
| Sistema de coordenadas | UTM 19S (EPSG:32719) para procesar — trabaja en metros |
| Vectores | GeoPackage (`.gpkg`), no shapefile. Al cliente se le puede exportar KMZ/SHP |
| Rásters | GeoTIFF con compresión (`COMPRESS=DEFLATE`), COG si se va a publicar |
| Entregables | `<cliente>_<finca>_<producto>_<fecha>.pdf` |

## Datos pesados (fuera de git)

Fotos crudas y ortomosaicos pesan GB: van en Google Drive (o disco
compartido) con **la misma estructura de carpetas**. El `.gitignore` ya
excluye `*.tif`, `*.jpg`, `01_crudos/` y `02_ortomosaicos/`. En
`proyecto.yaml` se anota el link de Drive de cada vuelo.

## Arrancar un vuelo nuevo

```bash
./scripts/nuevo_vuelo.sh <cliente> <finca> <AAAA-MM-DD> <mavic3m|mavic3t>
```

Crea las carpetas y copia `proyecto.yaml` / `finca.yaml` desde plantillas
para completar.

## Viñedo: cuarteles primero, análisis después

Los límites se aprueban **antes** de correr el análisis, así no se procesa
todo con un cuartel mal cortado.

```bash
# 1) Propuesta de cuarteles (automática por callejones si la finca no tiene límites)
python scripts/procesar_vid.py --ndvi NDVI.tif --rgb RGB.tif --salida <vuelo> --n-cuarteles 5
#    → 03_analisis/revision_cuarteles.png / .csv + cuarteles_auto.gpkg / .kmz, y FRENA.

# 2) Corregir: QGIS sobre el ortomosaico (recomendado, precisión de cm) o Google Earth
#    (el KMZ puede quedar corrido 1–3 m: dejar margen hacia adentro). Campo/nombre con el n.º.
python scripts/procesar_vid.py ... --cuarteles mis_cuarteles.kmz      # vuelve a frenar para revisar

# 3) Aprobar y analizar: guarda <finca>/limites/cuarteles.gpkg (lo usan los próximos vuelos)
python scripts/procesar_vid.py ... --cuarteles mis_cuarteles.kmz --aprobar-cuarteles

# 4) Visor de análisis (capas, histogramas, NDVI por hilera, recortes de control)
python scripts/exportar_visor.py --ndvi NDVI.tif --rgb RGB.tif --salida <vuelo>
```

El control automático avisa superficies fuera del ortomosaico, cuarteles con
poca vegetación (callejones o caminos incluidos) y superposiciones, pero **no**
detecta árboles o cortinas metidos dentro de un cuartel: el mapa se mira a ojo.

## Nogal: conteo, faltas, tamaño y NDVI por árbol

Necesita el **DSM** además del NDVI y el RGB (la altura de cada árbol = DSM − terreno).
Mismo flujo de cuarteles que vid (automáticos → revisar → `--aprobar-cuarteles`); si la finca ya
tiene `limites/cuarteles.gpkg` se usa directo, y los cuarteles fuera del vuelo se omiten.

```bash
python scripts/procesar_nogal.py --ndvi NDVI.tif --rgb RGB.tif --dsm DSM.tif --salida <vuelo>
python scripts/exportar_visor_nogal.py --ndvi NDVI.tif --rgb RGB.tif --salida <vuelo>
```

Revisar siempre `03_analisis/control_arboles.png` (puntos y faltas sobre el RGB). Método y límites
en `metodos/nogal_conteo_volumen.md`.

### Corregir el conteo en QGIS

Las correcciones a mano van en **`<vuelo>/correcciones.gpkg`** (lo crea la primera corrida). El
proceso las aplica cada vez que se corre, así que nunca se pierden aunque cambien los parámetros.
`arboles.gpkg` y `faltas.gpkg` **no se editan**: se regeneran.

1. Armar el proyecto QGIS del vuelo (una vez; la primera vez crea las pirámides del RGB):
   ```powershell
   & "C:\Program Files\QGIS 3.40.11\bin\python-qgis-ltr.bat" scripts\qgis\proyecto_nogal.py --rgb <RGB.tif> --ndvi <NDVI.tif> --salida <vuelo>
   ```
2. Abrir `<vuelo>/revision_qgis.qgz`. Capa **Correcciones (editar acá)** → lápiz → *Agregar punto*
   → clic en el mapa → elegir el tipo (queda el último elegido, así se marcan varios seguidos):
   - **Agregar árbol**: en el centro del árbol que no contó.
   - **Quitar árbol**: sobre (o cerca, < 2 m) del punto contado de más.
   - **Agregar falta**: en el lugar del marco donde falta la planta.
   - **Quitar falta**: sobre la cruz que no es falta.
   Un "agregar árbol" encima de una falta automática también la borra.
3. **Cuarteles**: editar la capa *Cuarteles de la finca* (herramienta de vértices, con
   *Enganche* activado para que no se superpongan con el vecino). Esa capa es
   `limites/cuarteles.gpkg`: vale para todos los vuelos de la finca.
4. Guardar la edición, **cerrar QGIS** y volver a correr `procesar_nogal.py` (y el visor).
   Si QGIS quedó abierto, el script avisa al principio.

La tabla por cuartel trae el **error medido**: `arboles_agregados`, `arboles_quitados`,
`faltas_agregadas`, `faltas_quitadas` y `error_conteo_pct` (solo sobre lo que se revisó). Si un
cuartel acumula muchos "quitar árbol" seguidos en la hilera, la distancia entre plantas medida es
corta: fijarla en `finca.yaml` (`overrides: {arboles: {distancia_plantas_m: 5.0}}`).

El visor lee sus datos con `fetch`, así que se abre con un servidor local, no con doble clic:

```bash
python -m http.server 8765 --directory <vuelo>/03_analisis/visor   # y abrir http://127.0.0.1:8765
```
