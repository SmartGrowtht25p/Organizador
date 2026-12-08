# CLAUDE.md — I+D Mapeos

Contexto para Claude Code al trabajar en esta carpeta.

## Negocio

Smart Growth (Mendoza) vende mapeos con dron. Lo que más se vende es
**Mavic 3 Multiespectral → NDVI + ortomosaico RGB**. A veces térmico
(Mavic 3T). El cliente pide el mapa de toda la finca o uno por cuartel.
Cada cultivo tiene su propio producto:

| Cultivo | Base | Extras que pueden pedir |
|---|---|---|
| Vid | NDVI **sin interfilar** (malezas meten ruido) | fallas, metros lineales de canopia, conteo de postes |
| Nogal | conteo de árboles (siempre) + NDVI promedio por árbol | volumen de copa, faltas, replantes |
| Papa | NDVI en clases planta chica / mediana / grande | perfil radial de NDVI desde el centro del pivot (detectar fallas de riego) |

Detalle de cada método en `metodos/`. Parámetros por cultivo en
`config/cultivos/*.yaml` — **no hardcodear umbrales en el código**, leerlos
de ahí o de `finca.yaml` / `proyecto.yaml` (en ese orden de prioridad:
proyecto > finca > cultivo).

## Organización

- Proyectos: `proyectos/<cliente>/<finca>/vuelos/<AAAA-MM-DD>_<sensor>/`.
  Ver README.md.
- Código reutilizable en `src/sgmapeos/`; nada de lógica copiada dentro de
  carpetas de clientes. Si un cliente necesita algo nuevo, se generaliza en
  `src/` y se activa por config.
- Notebooks solo para explorar; lo que sirve se pasa a `src/`.

## Reglas técnicas

- Python 3.11+, stack: `rasterio`, `geopandas`, `shapely`, `numpy`,
  `scipy`, `scikit-image`, `matplotlib`. Evitar dependencias raras.
- Procesar en UTM 19S (EPSG:32719). Áreas en ha, longitudes en m.
- Leer reflectancia ya calibrada (salida de DJI Terra / Pix4Dfields con
  panel/sensor de luz). Si viene en DN, avisar antes de calcular índices.
- Escala de color NDVI **fija** entre fechas y clientes (ver
  `config/estilo_reporte.yaml`), salvo que se pida explícitamente
  escala relativa. Así los mapas son comparables.
- No commitear rásters ni fotos (el `.gitignore` ya lo cubre).
- Todo número que va al cliente debe poder rastrearse: guardar en
  `03_analisis/` la tabla (CSV) de la que sale cada mapa/cifra.
- Idioma: código y comentarios en español está bien; nombres de
  variables/funciones en español sin acentos.
