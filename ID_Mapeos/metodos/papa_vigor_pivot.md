# Papa — clases de vigor y perfil radial del pivot

## Clases chica / mediana / grande
1. NDVI → enmascarar suelo (NDVI < 0.25).
2. Clasificar en 3 clases por cuantiles (relativo al lote) o cortes fijos
   (comparables entre fechas). Por defecto cuantiles; dejar los cortes
   usados en el reporte.
3. Superficie (ha y %) por clase.

## Perfil radial (falla de riego)
1. Centro del pivot (`finca.yaml: pivot.centro` o se ajusta un círculo al perímetro).
2. Distancia de cada píxel al centro → anillos de `ancho_anillo_m`.
3. NDVI medio (y p10/p90) por anillo → gráfico NDVI vs. distancia.
   Una caída en un radio específico = tramo del pivot con problema
   (boquilla, presión, aspersor) — se ubica en qué torre cae.
4. Opcional: perfil angular (NDVI por sector de 10°) → huellas, sectores
   mal regados, problemas de suelo.

## Salidas
Mapa de clases, tabla de superficies, gráfico radial con las torres
marcadas (si se cargan distancias de torres en `finca.yaml`).
