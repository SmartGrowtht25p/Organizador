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
