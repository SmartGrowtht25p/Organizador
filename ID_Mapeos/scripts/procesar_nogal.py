#!/usr/bin/env python
"""Nogal: conteo de árboles por cuartel, faltas, tamaño de copa (chica/mediana/grande) y NDVI por árbol.

Uso:
    python scripts/procesar_nogal.py --ndvi NDVI.tif --rgb RGB.tif --dsm DSM.tif
        --salida proyectos/<cliente>/<finca>/vuelos/<fecha>_mavic3m
        [--cuarteles cuarteles.gpkg|.shp|.kmz] [--solo-cuarteles] [--aprobar-cuarteles] [--resolucion 0.2]

Necesita el DSM de la fotogrametría (DJI Terra / Pix4D): la altura de cada árbol sale de DSM − terreno,
y es lo que permite separar árboles con copas que se tocan en la hilera.

Cuarteles: igual que vid (se revisan ANTES de analizar).
1. Sin límites: bloques de plantación automáticos → 03_analisis/cuarteles_auto.gpkg/.kmz y FRENA.
2. Se corrigen en QGIS o Google Earth y se vuelve a correr con --cuarteles <archivo> (un KMZ frena otra vez).
3. --aprobar-cuarteles los guarda en <finca>/limites/cuarteles.gpkg y analiza. Un gpkg/shp se usa sin frenar.
Los cuarteles sin datos en este vuelo (fuera del ortomosaico) se omiten del análisis.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sgmapeos.config import cargar_config, cargar_yaml  # noqa: E402
from sgmapeos.io.raster import (guardar, leer_banda_en_grilla, leer_ndvi, leer_rgb_en_grilla,  # noqa: E402
                                leer_rgb_ventana)
from sgmapeos.nogal import procesar_nogal  # noqa: E402
from sgmapeos.reportes import mapas  # noqa: E402
from sgmapeos.segmentacion.hileras import umbral_vegetacion  # noqa: E402
from sgmapeos.zonal.cuarteles import (cuarteles_por_bloques, guardar_kmz, leer_cuarteles,  # noqa: E402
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


def kmz_puntos(g, ruta, nombre):
    """Puntos a KMZ (para llevar las faltas al campo en el celular)."""
    k = g.to_crs(4326).copy()
    k["Name"] = [nombre(r) for r in k.itertuples()]
    with tempfile.TemporaryDirectory() as td:
        kml = Path(td) / "doc.kml"
        k[["Name", "cuartel", "hilera", "geometry"]].to_file(kml, driver="KML")
        with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(kml, "doc.kml")


def salidas_libres(carpeta):
    """Falla al principio (no después de varios minutos) si QGIS u otro programa tiene abiertas las salidas:
    en Windows un archivo abierto no se puede reemplazar."""
    tomados = []
    for p in list(carpeta.glob("*.gpkg")) + list(carpeta.glob("*.tif")):
        tmp = p.with_name(p.name + ".chk")
        try:
            os.replace(p, tmp)
            os.replace(tmp, p)
        except PermissionError:
            tomados.append(p.name)
    if tomados:
        raise SystemExit(f"Hay archivos de 03_analisis abiertos en otro programa ({', '.join(tomados)}). "
                         "Cerrá el proyecto en QGIS (guardando las correcciones) y volvé a correr.")


def crear_correcciones(ruta, crs):
    """correcciones.gpkg vacío (puntos con `tipo` y `nota`) para editar en QGIS."""
    g = gpd.GeoDataFrame({"tipo": pd.Series(dtype="str"), "nota": pd.Series(dtype="str")},
                         geometry=gpd.GeoSeries([], crs=crs))
    g.to_file(ruta, driver="GPKG", layer="correcciones", geometry_type="Point")


def grilla_vista(grilla):
    fv = mapas.factor_vista(grilla)
    return fv, grilla.__class__(grilla.transform * grilla.transform.scale(fv), grilla.crs,
                                grilla.alto // fv, grilla.ancho // fv)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ndvi", required=True)
    ap.add_argument("--rgb", required=True)
    ap.add_argument("--dsm", required=True, help="modelo de superficie (DSM) de la fotogrametría")
    ap.add_argument("--salida", required=True, help="carpeta del vuelo")
    ap.add_argument("--cuarteles", help="cuarteles: gpkg/shp/geojson (campo 'cuartel') o KMZ/KML de Google Earth")
    ap.add_argument("--solo-cuarteles", action="store_true")
    ap.add_argument("--aprobar-cuarteles", action="store_true")
    ap.add_argument("--resolucion", type=float, help="m/píxel de procesamiento (pisa la config)")
    a = ap.parse_args(argv)

    vuelo = Path(a.salida).resolve()
    analisis, entreg = vuelo / "03_analisis", vuelo / "04_entregables"
    analisis.mkdir(parents=True, exist_ok=True)
    entreg.mkdir(parents=True, exist_ok=True)
    finca_dir = vuelo.parent.parent
    proyecto, finca_yaml = vuelo / "proyecto.yaml", finca_dir / "finca.yaml"
    cfg = cargar_config("nogal", finca_yaml if finca_yaml.exists() else None,
                        proyecto if proyecto.exists() else None)
    meta = cargar_yaml(proyecto) if proyecto.exists() else {}
    fecha = str(meta.get("fecha_vuelo") or vuelo.name.split("_")[0])
    cliente, finca = finca_dir.parent.name, finca_dir.name
    resol = a.resolucion or cfg["proceso"]["resolucion_m"]
    estilo = cfg["estilo"]
    nombre = lambda prod, ext="png": entreg / f"{cliente}_{finca}_{prod}_{fecha}.{ext}"  # noqa: E731

    salidas_libres(analisis)
    log(f"Leyendo NDVI ({resol} m/px)…")
    ndvi, grilla = leer_ndvi(a.ndvi, resolucion=resol)
    valido = np.isfinite(ndvi)
    log(f"Grilla {grilla.ancho}×{grilla.alto} px, {grilla.crs}")

    # ---------------------------------------------------------------- cuarteles
    ruta_lim = finca_dir / "limites" / "cuarteles.gpkg"
    thr0 = umbral_vegetacion(ndvi[valido])
    if a.cuarteles:
        ruta_cu = Path(a.cuarteles)
        cuarteles = leer_cuarteles(ruta_cu, grilla.crs, log=log)
        origen, a_revisar = ruta_cu.name, ruta_cu.suffix.lower() in (".kmz", ".kml")
    elif ruta_lim.exists():
        cuarteles, origen, a_revisar = leer_cuarteles(ruta_lim, grilla.crs, log=log), ruta_lim.name, False
    else:
        log("Sin cuarteles.gpkg: bloques de plantación automáticos…")
        cuarteles, _ = cuarteles_por_bloques(valido & (ndvi > thr0), valido, grilla, cfg["cuarteles"])
        cuarteles.to_file(analisis / "cuarteles_auto.gpkg", driver="GPKG")
        guardar_kmz(cuarteles, analisis / "cuarteles_auto.kmz")
        origen, a_revisar = "automático", True
    log(f"Cuarteles: {len(cuarteles)} ({origen})")

    filas_cu, avisos = revisar_cuarteles(cuarteles, ndvi, grilla, thr0)
    escribir_csv(analisis / "revision_cuarteles.csv", filas_cu)
    sin_dato = [f["cuartel"] for f in filas_cu if f["con_dato_pct"] < 50]
    avisos = [x for x in avisos if not any(x.startswith(f"Cuartel {c}:") for c in sin_dato)]
    if sin_dato:
        log(f"Cuarteles fuera de este vuelo (se omiten): {sin_dato}")
    for x in avisos:
        log(f"AVISO cuarteles: {x}")
    if a.aprobar_cuarteles:
        ruta_lim.parent.mkdir(parents=True, exist_ok=True)
        cuarteles.to_file(ruta_lim, driver="GPKG")
        log(f"Cuarteles aprobados → {ruta_lim}")
        a_revisar = False
    cu_vuelo = cuarteles[~cuarteles["cuartel"].isin(sin_dato)].reset_index(drop=True)
    if a.solo_cuarteles or a_revisar:
        fv, gv = grilla_vista(grilla)
        rgb = leer_rgb_en_grilla(a.rgb, gv)
        mapas.mapa_revision_cuarteles(rgb, gv, cu_vuelo, [f for f in filas_cu if f["cuartel"] not in sin_dato],
                                      avisos, analisis / "revision_cuarteles.png",
                                      f"{finca.replace('_', ' ').title()} — revisión de cuarteles",
                                      f"Origen: {origen}. Aprobar antes de correr el análisis.", estilo)
        log(f"Revisión: {analisis / 'revision_cuarteles.png'}. Para aprobar: --aprobar-cuarteles")
        return

    # ---------------------------------------------------------------- análisis
    ruta_corr = vuelo / "correcciones.gpkg"
    if ruta_corr.exists():
        corr = gpd.read_file(ruta_corr)
    else:
        corr = None
        crear_correcciones(ruta_corr, grilla.crs)
        log(f"Creado {ruta_corr.name} vacío: ahí van las correcciones manuales (QGIS).")
    log("Leyendo DSM…")
    dsm = leer_banda_en_grilla(a.dsm, grilla)
    res = procesar_nogal(ndvi, dsm, grilla, cu_vuelo, cfg, correcciones=corr, log=log)
    del dsm
    guardar(analisis / "dtm.tif", res.dtm, grilla, nodata=float("nan"))
    guardar(analisis / "chm.tif", res.chm, grilla, nodata=float("nan"))
    guardar(analisis / "copas.tif", res.copas, grilla, nodata=0)
    cols = ["id", "cuartel", "hilera", "x", "y", "altura_m", "area_copa_m2", "diametro_copa_m", "volumen_m3",
            "ndvi_medio", "tamano", "vigor", "replante", "origen", "geometry"]
    arb = res.arboles[cols]
    arb.to_file(analisis / "arboles.gpkg", driver="GPKG")
    escribir_csv(analisis / "tabla_arboles.csv", arb.drop(columns="geometry").to_dict("records"))
    res.faltas.to_file(analisis / "faltas.gpkg", driver="GPKG")
    res.hileras.to_file(analisis / "hileras.gpkg", driver="GPKG")
    escribir_csv(analisis / "tabla_cuarteles.csv", res.tabla)
    with open(analisis / "parametros_corrida.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(dict(ndvi=str(a.ndvi), rgb=str(a.rgb), dsm=str(a.dsm), resolucion_m=resol,
                            cuarteles=origen, cuarteles_omitidos=sin_dato, avisos_cuarteles=avisos,
                            cortes_tamano=res.cortes_tamano, cortes_vigor=res.cortes_vigor,
                            por_cuartel={int(k): {kk: float(vv) for kk, vv in v.items()} for k, v in res.info.items()},
                            config={k: v for k, v in cfg.items() if k != "estilo"}),
                       f, allow_unicode=True, sort_keys=False)
    tot_a, tot_f = len(res.arboles), len(res.faltas)
    log(f"TOTAL: {tot_a} árboles, {tot_f} faltas ({100 * tot_f / max(tot_a + tot_f, 1):.1f} %)")
    for r in res.tabla:
        if r["arboles_agregados"] + r["arboles_quitados"] + r["faltas_agregadas"] + r["faltas_quitadas"]:
            log(f"Error medido cuartel {r['cuartel']}: {r['arboles_agregados']} árboles no detectados, "
                f"{r['arboles_quitados']} de más ({r['error_conteo_pct']:.1f} % del conteo); "
                f"faltas +{r['faltas_agregadas']}/−{r['faltas_quitadas']}")

    # entregables vectoriales para el cliente
    if tot_f:
        kmz_puntos(res.faltas, nombre("faltas", "kmz"), lambda r: f"Falta C{r.cuartel} H{r.hilera}")
        res.faltas[["cuartel", "hilera", "geometry"]].to_file(nombre("faltas", "gpkg"), driver="GPKG")

    # ---------------------------------------------------------------- mapas
    log("Mapas…")
    fv, gv = grilla_vista(grilla)
    rgb = leer_rgb_en_grilla(a.rgb, gv)
    titulo = f"{finca.replace('_', ' ').title()} — vuelo {fecha}"
    mapas.mapa_rgb(rgb, gv, cu_vuelo, nombre("rgb_cuarteles"), titulo, "Ortomosaico RGB y cuarteles", estilo)
    ct = res.cortes_tamano
    mapas.mapa_arboles(rgb, gv, cu_vuelo, res.arboles, res.faltas, nombre("conteo_arboles"), titulo,
                       f"{tot_a:,} árboles y {tot_f:,} faltas. Tamaño por área de copa: chica < {ct[0]:.0f} m², "
                       f"grande > {ct[1]:.0f} m²".replace(",", "."), estilo)
    mapas.mapa_arboles(rgb, gv, cu_vuelo, res.arboles, res.faltas, nombre("faltas"), titulo,
                       f"Faltas: posiciones del marco de plantación sin árbol de más de "
                       f"{cfg['arboles']['altura_min_m']:g} m ({tot_f:,})".replace(",", "."), estilo, ver_arboles=False)
    lut = np.full(max(int(res.copas.max()), int(res.arboles["id"].max())) + 1, np.nan, "float32")
    lut[res.arboles["id"].to_numpy()] = res.arboles["ndvi_medio"].to_numpy()
    cop_v = mapas.reducir(res.copas, fv, modo="primero")
    vmin, vmax = estilo["ndvi"]["rango"]
    mapas.mapa_copas(lut[cop_v], gv, cu_vuelo, nombre("ndvi_por_arbol"), titulo,
                     "NDVI medio de cada copa (sin suelo ni interfilar)", estilo, fondo_rgb=rgb,
                     cmap=estilo["ndvi"]["paleta"], vmin=vmin, vmax=vmax,
                     etiqueta=f"NDVI medio de la copa (escala fija {vmin:g}–{vmax:g})")
    lut_cl = np.zeros(max(int(res.copas.max()), int(res.arboles["id"].max())) + 1, "uint8")
    lut_cl[res.arboles["id"].to_numpy()] = res.arboles["clase_vigor"].to_numpy()
    metodo = cfg["clases_vigor"]["metodo"]
    mapas.mapa_vigor(lut_cl[cop_v], gv, cu_vuelo, nombre("vigor_por_arbol"), titulo,
                     f"Vigor de cada árbol por NDVI medio de la copa — cortes por "
                     f"{'terciles de la finca' if metodo == 'cuantiles' else 'valores fijos'}",
                     estilo, res.cortes_vigor, fondo_rgb=rgb)
    lut[res.arboles["id"].to_numpy()] = res.arboles["altura_m"].to_numpy()
    mapas.mapa_copas(lut[cop_v], gv, cu_vuelo, nombre("altura_arboles"), titulo,
                     "Altura de cada árbol (DSM − terreno)", estilo, fondo_rgb=rgb, cmap="viridis",
                     vmin=0, vmax=float(np.nanpercentile(res.arboles["altura_m"], 99)), etiqueta="Altura (m)")
    if cfg["productos"].get("volumen_copa"):
        lut[res.arboles["id"].to_numpy()] = res.arboles["volumen_m3"].to_numpy()
        mapas.mapa_copas(lut[cop_v], gv, cu_vuelo, nombre("volumen_copa"), titulo,
                         "Volumen aparente de copa (suma de alturas × área)", estilo, fondo_rgb=rgb,
                         cmap="viridis", vmin=0, vmax=float(np.nanpercentile(res.arboles["volumen_m3"], 99)),
                         etiqueta="Volumen (m³)")
    mapas.grafico_cuarteles_nogal(res.tabla, nombre("grafico_cuarteles"), titulo,
                                  "Plantas por tamaño y faltas por cuartel", estilo)
    del rgb

    log("Recortes de control…")
    lado = cfg["control"]["zoom_m"]
    recs = []
    for fila, sl, ext in mapas.ventanas_control(cu_vuelo, grilla, lado):
        img, ext_rgb = leer_rgb_ventana(a.rgb, (ext[0], ext[2], ext[1], ext[3]), grilla.crs,
                                        cfg["control"]["resolucion_rgb_m"])
        dentro = lambda g: g[(g.x >= ext[0]) & (g.x <= ext[1]) & (g.y >= ext[2]) & (g.y <= ext[3])]  # noqa: E731
        recs.append(dict(rgb=img, ext_rgb=ext_rgb, ext_m=ext, copas=res.copas[sl],
                         arboles=dentro(res.arboles), faltas=dentro(res.faltas) if tot_f else res.faltas,
                         nombre=f"Cuartel {fila['cuartel']} ({lado:g}×{lado:g} m)"))
    mapas.control_arboles(recs, analisis / "control_arboles.png", f"Control de conteo — {titulo}",
                          "Puntos = árbol detectado (color = tamaño), cruz = falta, amarillo = contorno de copa")
    log("Listo: rásters y tablas en 03_analisis/, mapas en 04_entregables/")


if __name__ == "__main__":
    main()
