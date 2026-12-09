#!/usr/bin/env python
"""Viñedo: NDVI solo de la canopia por cuartel (camino corto) y, opcional, metros lineales y fallas.

Uso:
    python scripts/procesar_vid.py --ndvi NDVI.tif --rgb RGB.tif --salida proyectos/<cliente>/<finca>/vuelos/<fecha>_mavic3m
        [--cuarteles cuarteles.gpkg|.kmz] [--solo-cuarteles] [--aprobar-cuarteles]
        [--n-cuarteles 5] [--metros-lineales] [--resolucion 0.05]

`--salida` es la carpeta del vuelo: si tiene proyecto.yaml (y ../../finca.yaml) se usan sus `overrides`.
Rásters, tablas y vectores van a 03_analisis/; los mapas para el cliente a 04_entregables/.

Cuarteles (se revisan ANTES de analizar):
1. Sin límites: se separan automáticamente por callejones → 03_analisis/cuarteles_auto.gpkg y .kmz,
   revision_cuarteles.png/.csv, y el script FRENA.
2. Se corrigen en QGIS (gpkg) o Google Earth (kmz) y se vuelve a correr con --cuarteles <archivo>.
   Un KMZ/KML también frena para revisión (Google Earth puede estar corrido 1–3 m).
3. Con --aprobar-cuarteles se guardan en <finca>/limites/cuarteles.gpkg y se analiza. Los próximos
   vuelos de la finca los usan directo. Un gpkg pasado con --cuarteles se usa sin frenar.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sgmapeos.config import cargar_config, cargar_yaml  # noqa: E402
from sgmapeos.io.raster import guardar, leer_ndvi, leer_rgb_en_grilla, leer_rgb_ventana  # noqa: E402
from sgmapeos.reportes import mapas  # noqa: E402
from sgmapeos.segmentacion.hileras import umbral_vegetacion  # noqa: E402
from sgmapeos.vid import procesar_vid  # noqa: E402
from sgmapeos.zonal.cuarteles import (cuarteles_automaticos, guardar_kmz, leer_cuarteles,  # noqa: E402
                                      revisar_cuarteles)


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def escribir_csv(ruta, filas):
    if not filas:
        return
    cols = list(filas[0].keys())
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in filas:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})


def recortes_control(res, grilla, ruta_rgb, cfg_c, log):
    """Un recorte de ~20×20 m por cuartel, centrado en un punto interior."""
    lado = cfg_c["zoom_m"]
    out = []
    for fila, sl, ext_m in mapas.ventanas_control(res.cuarteles, grilla, lado):
        rgb, ext_rgb = leer_rgb_ventana(ruta_rgb, (ext_m[0], ext_m[2], ext_m[1], ext_m[3]),
                                        grilla.crs, cfg_c["resolucion_rgb_m"])
        out.append(dict(rgb=rgb, ext_rgb=ext_rgb, mascara=res.mascara[sl], franja=res.franja[sl],
                        ext_m=ext_m, nombre=f"Cuartel {fila['cuartel']}  ({lado:g}×{lado:g} m)"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ndvi", required=True)
    ap.add_argument("--rgb", required=True)
    ap.add_argument("--salida", required=True, help="carpeta del vuelo")
    ap.add_argument("--cuarteles", help="cuarteles: gpkg/shp/geojson (campo 'cuartel') o KMZ/KML de Google Earth")
    ap.add_argument("--solo-cuarteles", action="store_true",
                    help="solo arma el mapa y la tabla de revisión de cuarteles, sin analizar")
    ap.add_argument("--aprobar-cuarteles", action="store_true",
                    help="da por buenos los cuarteles (los guarda en <finca>/limites/cuarteles.gpkg) y sigue")
    ap.add_argument("--n-cuarteles", type=int, help="n.º de cuarteles para la separación automática")
    ap.add_argument("--metros-lineales", action="store_true", help="camino largo: metros lineales y fallas")
    ap.add_argument("--resolucion", type=float, help="m/píxel de procesamiento (pisa la config)")
    a = ap.parse_args(argv)

    vuelo = Path(a.salida).resolve()
    analisis, entreg = vuelo / "03_analisis", vuelo / "04_entregables"
    analisis.mkdir(parents=True, exist_ok=True)
    entreg.mkdir(parents=True, exist_ok=True)
    finca_dir = vuelo.parent.parent
    proyecto = vuelo / "proyecto.yaml"
    finca_yaml = finca_dir / "finca.yaml"
    cfg = cargar_config("vid", finca_yaml if finca_yaml.exists() else None,
                        proyecto if proyecto.exists() else None)
    meta = cargar_yaml(proyecto) if proyecto.exists() else {}
    fecha = meta.get("fecha_vuelo") or vuelo.name.split("_")[0]
    cliente, finca = finca_dir.parent.name, finca_dir.name
    if a.n_cuarteles:
        cfg["cuarteles"]["n"] = a.n_cuarteles
    resol = a.resolucion if a.resolucion is not None else cfg["segmentacion"].get("resolucion_m")
    estilo = cfg["estilo"]
    nombre = lambda prod, ext="png": entreg / f"{cliente}_{finca}_{prod}_{fecha}.{ext}"  # noqa: E731

    log(f"Leyendo NDVI ({resol} m/px)…")
    ndvi, grilla = leer_ndvi(a.ndvi, resolucion=resol)
    log(f"Grilla {grilla.ancho}×{grilla.alto} px, {grilla.crs}")
    valido = np.isfinite(ndvi)

    # ---------------------------------------------------------------- cuarteles
    # Se usan sin frenar: limites/cuarteles.gpkg de la finca o un gpkg/shp pasado con --cuarteles.
    # Se frenan para revisión: los automáticos y los KMZ/KML, salvo --aprobar-cuarteles.
    ruta_lim = finca_dir / "limites" / "cuarteles.gpkg"
    diag_cu = {}
    thr0 = umbral_vegetacion(ndvi[valido], cfg["segmentacion"].get("ndvi_min_canopia"))
    if a.cuarteles:
        ruta_cu = Path(a.cuarteles)
        cuarteles = leer_cuarteles(ruta_cu, grilla.crs, log=log)
        origen = ruta_cu.name
        a_revisar = ruta_cu.suffix.lower() in (".kmz", ".kml")
        log(f"Cuarteles desde {ruta_cu} ({len(cuarteles)})")
    elif ruta_lim.exists():
        cuarteles, origen, a_revisar = leer_cuarteles(ruta_lim, grilla.crs, log=log), ruta_lim.name, False
        log(f"Cuarteles aprobados de la finca: {ruta_lim} ({len(cuarteles)})")
    else:
        log("Sin cuarteles.gpkg: separación automática por callejones…")
        cuarteles, diag_cu = cuarteles_automaticos(valido & (ndvi > thr0), valido, grilla,
                                                  cfg["cuarteles"]["n"], cfg["cuarteles"])
        cuarteles.to_file(analisis / "cuarteles_auto.gpkg", driver="GPKG")
        guardar_kmz(cuarteles, analisis / "cuarteles_auto.kmz")
        origen, a_revisar = "automático", True
        log(f"Callejones: {diag_cu}")

    filas_cu, avisos = revisar_cuarteles(cuarteles, ndvi, grilla, thr0,
                                         a.n_cuarteles or cfg["cuarteles"].get("n"))
    escribir_csv(analisis / "revision_cuarteles.csv", filas_cu)
    for x in avisos:
        log(f"AVISO cuarteles: {x}")
    if a.aprobar_cuarteles:
        ruta_lim.parent.mkdir(parents=True, exist_ok=True)
        cuarteles.to_file(ruta_lim, driver="GPKG")
        log(f"Cuarteles aprobados → {ruta_lim} (se usan en este y en los próximos vuelos de la finca).")
        a_revisar = False
    if a.solo_cuarteles or a_revisar:
        fv = mapas.factor_vista(grilla)
        gv = grilla.__class__(grilla.transform * grilla.transform.scale(fv), grilla.crs,
                              grilla.alto // fv, grilla.ancho // fv)
        rgb = leer_rgb_en_grilla(a.rgb, gv)
        ruta_png = analisis / "revision_cuarteles.png"
        mapas.mapa_revision_cuarteles(rgb, gv, cuarteles, filas_cu, avisos, ruta_png,
                                      f"{finca.replace('_', ' ').title()} — revisión de cuarteles",
                                      f"Origen: {origen}. Aprobar antes de correr el análisis.", estilo)
        log(f"Revisión: {ruta_png} y {analisis / 'revision_cuarteles.csv'}")
        if origen == "automático":
            log(f"Para corregir: editar {analisis / 'cuarteles_auto.gpkg'} en QGIS (o el .kmz en Google Earth) "
                "y volver a correr con --cuarteles <archivo>.")
        log("Para aprobar y seguir: volver a correr con --aprobar-cuarteles (los guarda en limites/).")
        return

    # camino corto
    res = procesar_vid(ndvi, grilla, cuarteles, cfg, log=log)
    guardar(analisis / "ndvi_canopia.tif", res.ndvi_canopia, grilla, nodata=float("nan"))
    guardar(analisis / "mascara.tif", res.mascara, grilla, nodata=0)
    guardar(analisis / "vigor_clases.tif", res.vigor_clases, grilla, nodata=0)
    if res.hileras_gdf is not None:
        res.hileras_gdf.to_file(analisis / "hileras.gpkg", driver="GPKG")
    escribir_csv(analisis / "tabla_cuarteles.csv", res.tabla)
    with open(analisis / "parametros_corrida.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(dict(ndvi=str(a.ndvi), rgb=str(a.rgb), resolucion_m=resol,
                            umbral_ndvi=res.umbral, cortes_vigor=res.cortes_vigor,
                            cuarteles=origen, avisos_cuarteles=avisos,
                            diag_cuarteles=diag_cu,
                            config={k: v for k, v in cfg.items() if k != "estilo"}),
                       f, allow_unicode=True, sort_keys=False)
    log("Rásters y tabla guardados en 03_analisis/")

    # mapas
    log("Leyendo RGB para mapas…")
    fv = mapas.factor_vista(grilla)
    gv = grilla.__class__(grilla.transform * grilla.transform.scale(fv), grilla.crs,
                          grilla.alto // fv, grilla.ancho // fv)
    rgb = leer_rgb_en_grilla(a.rgb, gv)
    titulo_base = f"{finca.replace('_', ' ').title()} — vuelo {fecha}"
    mapas.mapa_rgb(rgb, gv, cuarteles, nombre("rgb_cuarteles"), titulo_base,
                   "Ortomosaico RGB y cuarteles", estilo)
    mapas.mapa_ndvi(mapas.reducir(ndvi, fv), gv, cuarteles, nombre("ndvi_original"), titulo_base,
                    "NDVI original (incluye interfilar: suelo y malezas)", estilo)
    mapas.mapa_ndvi(mapas.reducir(res.ndvi_canopia, fv), gv, cuarteles, nombre("ndvi_canopia"),
                    titulo_base, "NDVI solo de la canopia (sin interfilar)", estilo, fondo_rgb=rgb,
                    etiqueta="NDVI canopia")
    vig = mapas.reducir(res.vigor_suave, fv)
    vig_cl = np.zeros(vig.shape, "uint8")
    ok = np.isfinite(vig)
    vig_cl[ok] = np.digitize(vig[ok], res.cortes_vigor) + 1
    metodo = cfg["clases_vigor"]["metodo"]
    mapas.mapa_vigor(vig_cl, gv, cuarteles, nombre("vigor"), titulo_base,
                     f"Vigor de canopia — cortes por {'terciles de la finca' if metodo == 'cuantiles' else 'valores fijos'}",
                     estilo, res.cortes_vigor, fondo_rgb=rgb)
    mapas.grafico_cuarteles(res.tabla, nombre("grafico_cuarteles"), titulo_base,
                            "NDVI medio por cuartel: canopia vs. sin filtrar vs. interfilar", estilo)
    del rgb
    log("Recortes de control (RGB alta resolución)…")
    rec = recortes_control(res, grilla, a.rgb, cfg["control"], log)
    mapas.control_hileras(rec, analisis / "control_hileras.png", f"Control hilera / interfilar — {titulo_base}",
                          f"Umbral NDVI {res.umbral:.2f}; franja = ± medio ancho alrededor del centro de hilera")
    log("Mapas guardados en 04_entregables/ y control en 03_analisis/")

    if a.metros_lineales:
        raise SystemExit("Camino largo (--metros-lineales): todavía no implementado.")


if __name__ == "__main__":
    main()
