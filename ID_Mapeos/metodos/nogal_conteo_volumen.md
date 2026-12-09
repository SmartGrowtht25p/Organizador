# Nogal — conteo de árboles, NDVI por árbol, volumen de copa

## Pipeline
1. De la fotogrametría: DSM (superficie) y DTM (terreno) → CHM = DSM − DTM.
2. Detección de árboles: máximos locales del CHM con ventana ~ marco de
   plantación. Fallback sin CHM: máximos en NDVI suavizado.
3. Delimitar copa de cada árbol (watershed sobre CHM, semillas = máximos).
4. Por árbol: altura, área de copa, **volumen de copa** (suma de CHM × área
   de píxel dentro de la copa), **NDVI promedio**.
5. Ajustar la grilla del marco de plantación → posiciones vacías = **faltas**;
   árboles con tamaño < 50% de la mediana del cuartel = **replantes**.

## Salidas
- Puntos (`arboles.gpkg`) con atributos por árbol.
- Tabla por cuartel: n° árboles, faltas, replantes, NDVI medio, volumen medio.
- Gráfico NDVI vs. volumen de copa (detecta árboles grandes con bajo vigor).

## Ojo
Volumen requiere vuelo con buen solapamiento (80/70) y, idealmente, una
pasada oblicua. Hojas caídas (invierno) → conteo más fácil, NDVI no sirve.
