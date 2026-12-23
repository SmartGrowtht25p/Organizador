# Nogal — conteo de árboles, faltas, tamaño de copa y NDVI por árbol

Código: `src/sgmapeos/nogal.py` + `src/sgmapeos/segmentacion/arboles.py`. Script: `scripts/procesar_nogal.py`.
Parámetros: `config/cultivos/nogal.yaml` (pisables en `finca.yaml` / `proyecto.yaml` → `overrides`).

## Entradas
NDVI (1 banda), RGB y **DSM** de la fotogrametría (DJI Terra / Pix4D). Todo se remuestrea a una
grilla de 20 cm en UTM 19S. Sin DSM no se separan bien árboles cuyas copas se tocan en la hilera.

## Pipeline
1. **Terreno (DTM)**: píxeles de suelo (NDVI < 0,35) → cota baja (percentil 20) por bloques de 2 m →
   se descartan bloques más altos que su entorno (arbustos) → interpolación y suavizado.
   **CHM = DSM − DTM** = altura sobre el suelo. Con terreno en pendiente (Altamira Alta baja ~20 m)
   el DSM solo no sirve.
2. **Copa** = CHM > 1 m y NDVI > 0,30 (saca postes y construcciones).
3. **Hileras** por cuartel (rango 4–12 m). En un marco casi cuadrado hay varias direcciones que parecen
   hilera (también las diagonales): se prueban las 6 más marcadas y queda la que alinea más árboles.
4. **Marco de plantación = hilera × distancia entre plantas.** La distancia es la separación más repetida
   entre árboles vecinos y se mide **por zona** (ventanas de 50 m): un cuartel puede tener dos marcos
   (avisa en el log). Las posiciones no son una regla rígida: es la cadena de puntos que mejor coincide
   con las copas, con ±25 % de tolerancia en cada separación (`segmentacion/marco.py`). Donde no hay copas,
   sigue sola a la distancia medida.
5. **Zona de búsqueda** alrededor de cada cruce (radio 0,4 × distancia), y dentro de ella se ubica el centro:
   - `auto`: hay un pico de altura ≥ 1,5 m con NDVI de copa → ese es el centro del árbol.
   - `marco`: sin pico propio, pero con copa ≥ 1,5 m centrada en la zona (copas que se tocan).
   - `marco_chico`: sobresale ≥ 0,3 m de lo que lo rodea, NDVI ≥ 0,2 y tiene pico propio (se sube por la copa
     hasta su punto más alto: si termina en el árbol vecino, no es otro árbol) → replante o árbol chico.
   - **falta**: nada de eso. Además tiene que haber al menos 4 árboles alrededor y árboles a los dos lados en
     su hilera; más de 6 posiciones vacías seguidas = zona sin plantar. En cabeceras no se marcan
     (`faltas_en_cabeceras: true` para contarlas).
   - `fuera_marco`: árbol claro que no cae en ninguna zona. Se cuenta igual y queda señalado para mirar.
   Dos picos cercanos son el mismo árbol, salvo que la copa baje claramente entre los dos.
   Una línea con menos del 25 % de árboles claros es camino o borde: no suma chicos ni faltas.

   **Validación (23/12/2026)** contra la revisión manual de Charly, 7 cuarteles, 8.315 árboles y 723 faltas
   (`nogal_validacion_2026-12-23.csv`, hecho con `scripts/evaluar_nogal.py --csv`):

   | | Método anterior | Marco + zona |
   |---|---|---|
   | Árboles encontrados | 96,0 % | **97,8 %** |
   | Árboles marcados que son reales | 97,8 % | 97,0 % |
   | Faltas encontradas | 33,7 % | **74,6 %** |
   | Faltas marcadas que son reales | 93,8 % | 79,1 % |

   Los parámetros se ajustaron con estos mismos cuarteles: en una finca nueva puede dar algo peor.
   La revisión de Presidente 2 no estaba terminada: parte de lo que figura "de más" ahí puede ser real.
   Quedaron afuera Pircas 5 (la revisión no estaba completa y la hilera salía en diagonal) y Pircas 6 (casi sin revisar).
   En copas cerradas (Presidente 4: 2.232 → 2.451 árboles) el conteo depende de la distancia entre plantas:
   confirmar el marco real con el cliente y, si hace falta, fijarlo.
   Lo que más se confunde: maleza alta sobre la hilera contada como árbol chico (`origen = marco_chico`).

6. **Copa de cada árbol**: watershed del CHM con una semilla por árbol →
   área, diámetro equivalente, altura (máximo), **volumen aparente** (Σ CHM × área de píxel), NDVI medio.
7. **Clases**:
   - Tamaño (por área de copa) relativo a la mediana de la finca: chica < 60 %, grande > 130 %.
   - Replante: < 50 % de la mediana de su cuartel.
   - Vigor: terciles del NDVI medio de copa de la finca (igual que vid).

8. **Correcciones manuales** (`<vuelo>/correcciones.gpkg`, editado en QGIS): se aplican por cuartel
   después de la detección. Primero se quita (el árbol/falta más cercano a < 2 m o a media distancia
   entre plantas), después se agrega. Un árbol agregado sin copa detectable (replante chico) queda con
   área 0, altura y NDVI del punto: cae como "chica" y replante. Cada árbol y falta lleva `origen`
   (auto / manual) y la tabla por cuartel el error medido. Guía de uso en el README.

## Salidas
- `03_analisis/`: `dtm.tif`, `chm.tif`, `copas.tif` (id de árbol), `arboles.gpkg` + `tabla_arboles.csv`,
  `faltas.gpkg`, `hileras.gpkg`, `tabla_cuarteles.csv`, `parametros_corrida.yaml`, `control_arboles.png`.
- `04_entregables/`: RGB + cuarteles, conteo (árboles por tamaño y faltas), faltas, NDVI por árbol,
  vigor por árbol, altura, gráfico por cuartel, `faltas.kmz` (para el celular en el campo) y `faltas.gpkg`.
- Visor: `scripts/exportar_visor_nogal.py` → `03_analisis/visor/`.

## Volumen de copa
Se calcula siempre como **volumen aparente** (lo que ve el dron desde arriba: no ve el hueco bajo la
copa). Sirve para comparar árboles y campañas del mismo vuelo/altura, no como m³ reales de follaje.
Con vuelo alto (DSM a ~6 cm) los bordes de copa se suavizan. Si un cliente lo pide en serio: vuelo
más bajo, solape 80/70 y una pasada oblicua. Mapa en entregables solo con `productos.volumen_copa: true`.

## Ojo
- Hojas caídas (invierno): conteo más fácil, NDVI no sirve.
- Si la distancia entre plantas medida no coincide con el marco real, fijarla en `finca.yaml`:
  `overrides: {arboles: {distancia_plantas_m: 5.0}}`.
