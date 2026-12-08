# Vid — NDVI sin interfilar

**Problema:** el interfilar (suelo + malezas) mete ruido: una maleza
verde da NDVI alto y "mejora" artificialmente el promedio del cuartel.

## Pipeline
1. Ortomosaico multiespectral en reflectancia → NDVI.
2. Recorte por cuartel (`limites/cuarteles.gpkg`).
3. Máscara de canopia:
   - v1: umbral NDVI con Otsu por cuartel (rápido, falla con mucha maleza).
   - v2: + orientación de hileras (FFT/Hough) → se conserva solo la franja
     de la hilera (ancho ~ 0.8–1 m) y se descarta el resto.
   - v3: + DSM: canopia = altura > 0.6 m. La forma más robusta.
4. NDVI promedio / mapa de vigor solo sobre píxeles de canopia.

## Productos extra
- **Fallas:** a lo largo de cada hilera, tramos sin canopia > `falla_largo_min_m`.
  Salida: puntos/líneas + % de falla por cuartel.
- **Metros lineales de canopia:** largo de hilera con canopia (esqueleto de la
  máscara), por cuartel.
- **Postes:** detección en RGB (objetos verticales, sombra regular a
  distancia fija en la hilera). I+D pendiente — validar contra conteo manual.

## Validación
Elegir 2–3 cuarteles de prueba y comparar fallas/postes con conteo a campo.
