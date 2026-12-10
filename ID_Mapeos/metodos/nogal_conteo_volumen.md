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
3. **Hileras** por cuartel: mismo detector que vid (perfil perpendicular), rango 4–12 m.
4. **Árboles**: máximos locales del CHM suavizado (> 1,5 m), asignados a la hilera más cercana
   (los que están a más de 0,35 × la distancia entre hileras se descartan).
   **Distancia entre plantas** = moda de la separación entre picos vecinos de la hilera.
   Picos a menos de 0,6 × esa distancia = mismo árbol (queda el más alto).
5. **Huecos de la hilera** (> 1,5 × distancia entre plantas) → posiciones del marco en el hueco.
   Cada posición se clasifica combinando **marco + altura + NDVI** y nunca queda vacía:
   - **árbol** (`origen = marco`): copa ≥ 1,5 m en un radio de 0,25 × distancia. Es un árbol cuyo
     pico el CHM no separó del vecino (copas que se tocan). Antes quedaba sin contar.
   - **árbol chico** (`origen = marco_chico`): en un disco de 0,7 m, altura ≥ 0,3 m y NDVI ≥ 0,2
     → replante o árbol chico, cuenta como árbol (y sale como replante).
   - **falta**: menos de 0,3 m en ese disco y además las condiciones de abajo.
   Calibración (cuartel 1 de Presidente, revisado completo a mano): coincide con la revisión en el
   81 % de los puntos corregidos/confirmados (antes 4 %). Medir con `scripts/evaluar_nogal.py`.
   La falta se confirma si (a) no hay copa > 1,5 m en un radio de 0,25 × la distancia,
   (b) las **dos** hileras vecinas tienen árbol a esa altura, y (c) la hilera no tiene más huecos que
   árboles. Así no se marcan faltas sobre caminos ni bordes. Consecuencias: en la primera y la última
   hilera de cada cuartel **no se marcan faltas**, y un replante de menos de 1,5 m cuenta como falta.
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
