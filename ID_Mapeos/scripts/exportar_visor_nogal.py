#!/usr/bin/env python
"""Arma el visor de análisis (HTML + capas livianas + datos) de un vuelo de nogal ya procesado.

Uso:
    python scripts/exportar_visor_nogal.py --ndvi NDVI.tif --rgb RGB.tif --salida <carpeta del vuelo>
        [--resolucion-vista 0.4]

Lee lo que dejó procesar_nogal.py en 03_analisis/ (chm.tif, copas.tif, arboles.gpkg, faltas.gpkg,
hileras.gpkg, tabla_cuarteles.csv, parametros_corrida.yaml) y escribe 03_analisis/visor/:
index.html (de plantillas/visor_nogal/), capas .jpg/.webp/.png, datos1.png (NDVI, altura, cuartel por
píxel), datos2.png (id de árbol por píxel) y datos.json (árboles, faltas, hileras, cuarteles, recortes).
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from matplotlib import colormaps
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sgmapeos.config import cargar_yaml  # noqa: E402
from sgmapeos.io.raster import Grilla, leer_ndvi, leer_rgb_en_grilla, leer_rgb_ventana  # noqa: E402
from sgmapeos.reportes.mapas import COL_TAMANO, reducir, ventanas_control  # noqa: E402
from sgmapeos.zonal.cuarteles import leer_cuarteles, rasterizar  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
TAM = ["chica", "mediana", "grande"]
VIG = ["bajo", "medio", "alto"]


def hexrgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def colorear(v, vmin, vmax, paleta):
    cm = colormaps[paleta]
    ok = np.isfinite(v)
    rgba = (cm(np.clip((np.nan_to_num(v) - vmin) / (vmax - vmin), 0, 1)) * 255).astype("uint8")
    rgba[..., 3] = np.where(ok, 255, 0)
    return rgba


def q8(v, lo, hi):
    """valor → 1..255 (0 = sin dato)."""
    out = np.zeros(v.shape, "uint8")
    ok = np.isfinite(v)
    out[ok] = (1 + np.round((np.clip(v[ok], lo, hi) - lo) / (hi - lo) * 254)).astype("uint8")
    return out


def guardar_img(arr, ruta, **kw):
    Image.fromarray(arr).save(ruta, **kw)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ndvi", required=True)
    ap.add_argument("--rgb", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--resolucion-vista", type=float, default=0.4)
    a = ap.parse_args(argv)

    vuelo = Path(a.salida).resolve()
    an = vuelo / "03_analisis"
    dv = an / "visor"
    dv.mkdir(exist_ok=True)
    par = cargar_yaml(an / "parametros_corrida.yaml")
    estilo = cargar_yaml(RAIZ / "config" / "estilo_reporte.yaml")
    meta_p = cargar_yaml(vuelo / "proyecto.yaml") if (vuelo / "proyecto.yaml").exists() else {}
    finca_dir = vuelo.parent.parent
    vmin, vmax = estilo["ndvi"]["rango"]
    paleta = estilo["ndvi"]["paleta"]

    print("Leyendo rásters de proceso…", flush=True)
    ndvi, g = leer_ndvi(a.ndvi, resolucion=par["resolucion_m"])
    with rasterio.open(an / "chm.tif") as s:
        chm = s.read(1)
    with rasterio.open(an / "copas.tif") as s:
        copas = s.read(1)
    assert chm.shape == ndvi.shape, "La grilla de 03_analisis no coincide: volver a correr procesar_nogal.py"

    ruta_cu = finca_dir / "limites" / "cuarteles.gpkg"
    if not ruta_cu.exists():
        ruta_cu = an / "cuarteles_auto.gpkg"
    cu = leer_cuarteles(ruta_cu, g.crs)
    cu = cu[~cu["cuartel"].isin(par.get("cuarteles_omitidos") or [])].reset_index(drop=True)
    lab = rasterizar(cu, g)
    with open(an / "tabla_cuarteles.csv", encoding="utf-8") as f:
        tabla = [{k: (int(v) if k == "cuartel" or k.startswith("n_") else float(v)) for k, v in r.items()}
                 for r in csv.DictReader(f)]
    arb = gpd.read_file(an / "arboles.gpkg").to_crs(g.crs)
    fal = gpd.read_file(an / "faltas.gpkg").to_crs(g.crs)
    hil = gpd.read_file(an / "hileras.gpkg").to_crs(g.crs)

    # ---- capas de vista
    fv = max(1, int(round(a.resolucion_vista / g.px)))
    H, W = g.alto // fv, g.ancho // fv
    gv = Grilla(g.transform * g.transform.scale(fv), g.crs, H, W)
    t = gv.transform
    print(f"Capas de vista {W}×{H} px a {gv.px:.2f} m…", flush=True)
    rgb = leer_rgb_en_grilla(a.rgb, gv)
    guardar_img(rgb, dv / "rgb.jpg", quality=82)
    nd_v = reducir(ndvi, fv)
    guardar_img(colorear(nd_v, vmin, vmax, paleta), dv / "ndvi.webp", quality=88)
    ch_v = reducir(chm, fv)
    hmax = float(np.ceil(np.nanpercentile(arb["altura_m"], 99)))
    alt = colorear(np.where(ch_v > 0.3, ch_v, np.nan), 0, hmax, "viridis")
    guardar_img(alt, dv / "altura.webp", quality=88)
    cop_v = reducir(copas, fv, modo="primero")
    n = max(int(copas.max()), int(arb["id"].max())) + 1   # árboles manuales pueden no tener copa
    lut_t = np.zeros((n, 4), "uint8")
    lut_v = np.zeros((n, 4), "uint8")
    ids = arb["id"].to_numpy()
    cols_v = [hexrgb(estilo["clases_vigor"]["colores"][k]) for k in VIG]
    for k, nombre in enumerate(TAM):
        lut_t[ids[arb["tamano"].to_numpy() == nombre]] = (*hexrgb(COL_TAMANO[nombre]), 255)
    for k, nombre in enumerate(VIG):
        lut_v[ids[arb["vigor"].to_numpy() == nombre]] = (*cols_v[k], 255)
    guardar_img(lut_t[cop_v], dv / "tamano.png", optimize=True)
    guardar_img(lut_v[cop_v], dv / "vigor.png", optimize=True)
    # datos por píxel (sin pérdida): R NDVI, G altura (0,1 m), B cuartel ; datos2 = id de árbol en 24 bits
    lab_v = reducir(lab, fv, modo="primero")
    d1 = np.dstack([q8(nd_v, -0.2, 0.9), q8(ch_v, 0, 25.4), lab_v.astype("uint8"), np.full((H, W), 255, "uint8")])
    guardar_img(d1, dv / "datos1.png", optimize=True)
    d2 = np.dstack([(cop_v >> 16) & 255, (cop_v >> 8) & 255, cop_v & 255]).astype("uint8")
    d2 = np.dstack([d2, np.full((H, W), 255, "uint8")])
    guardar_img(d2, dv / "datos2.png", optimize=True)
    del rgb

    a_px = lambda x, y: [round((x - t.c) / t.a, 1), round((y - t.f) / t.e, 1)]  # noqa: E731
    # árboles: [id, cuartel, hilera, px, py, altura, area, ndvi, tamaño (0-2), vigor (0-2), replante, volumen]
    arboles = [[int(r.id), int(r.cuartel), int(r.hilera), *a_px(r.x, r.y), round(r.altura_m, 2),
                round(r.area_copa_m2, 1), round(r.ndvi_medio, 3), TAM.index(r.tamano), VIG.index(r.vigor),
                int(bool(r.replante)), round(r.volumen_m3, 1)] for r in arb.itertuples()]
    faltas = [[int(r.cuartel), int(r.hilera), *a_px(r.x, r.y)] for r in fal.itertuples()]
    hileras = []
    for r in hil.itertuples():
        geoms = getattr(r.geometry, "geoms", [r.geometry])
        hileras.append(dict(id=int(r.id), cuartel=int(r.cuartel), hilera=int(r.hilera), largo_m=round(r.largo_m, 1),
                            n_arboles=int(r.n_arboles), n_faltas=int(r.n_faltas),
                            ndvi=None if not np.isfinite(r.ndvi_medio) else round(r.ndvi_medio, 3),
                            linea=[[a_px(x, y) for x, y in gg.simplify(0.5).coords] for gg in geoms]))
    cuarteles = []
    for _, fila in cu.iterrows():
        c = int(fila["cuartel"])
        polys = getattr(fila.geometry, "geoms", [fila.geometry])
        cuarteles.append(dict(cuartel=c, poligono=[[a_px(x, y) for x, y in p.exterior.coords] for p in polys],
                              tabla=next((r for r in tabla if r["cuartel"] == c), None)))

    # ---- recortes de control
    print("Recortes de control…", flush=True)
    lado = float(par["config"]["control"]["zoom_m"])
    recs = []
    for fila, sl, ext in ventanas_control(cu, g, lado):
        c = int(fila["cuartel"])
        img, _ = leer_rgb_ventana(a.rgb, (ext[0], ext[2], ext[1], ext[3]), g.crs, 0.04)
        guardar_img(img, dv / f"recorte_{c}.jpg", quality=85)
        cp = copas[sl]
        borde = ((cp != np.roll(cp, 1, 0)) | (cp != np.roll(cp, 1, 1))) & (cp > 0)
        ov = np.zeros((*cp.shape, 4), "uint8")
        ov[borde] = (255, 230, 0, 255)
        guardar_img(ov, dv / f"recorte_{c}_copas.png", optimize=True)
        recs.append(dict(cuartel=c, ext=[round(e, 2) for e in ext], lado_m=lado))

    datos = dict(
        finca=finca_dir.name.replace("_", " ").title(), cliente=finca_dir.parent.name.replace("_", " ").title(),
        fecha_vuelo=str(meta_p.get("fecha_vuelo") or vuelo.name.split("_")[0]), generado=str(date.today()),
        crs=str(g.crs), px_proceso_m=g.px, px_vista_m=gv.px, ancho=W, alto=H, xmin=t.c, ymax=t.f,
        rango_ndvi=[vmin, vmax], altura_max=hmax,
        paleta=(colormaps[paleta](np.linspace(0, 1, 64))[:, :3] * 255).astype(int).tolist(),
        paleta_altura=(colormaps["viridis"](np.linspace(0, 1, 64))[:, :3] * 255).astype(int).tolist(),
        colores_tamano=[COL_TAMANO[k] for k in TAM], colores_vigor=[estilo["clases_vigor"]["colores"][k] for k in VIG],
        cortes_tamano=par["cortes_tamano"], cortes_vigor=par["cortes_vigor"],
        variable_tamano=par["config"]["tamano"]["variable"], metodo_tamano=par["config"]["tamano"]["metodo"],
        metodo_vigor=par["config"]["clases_vigor"]["metodo"],
        altura_min_arbol=par["config"]["arboles"]["altura_min_m"],
        cuarteles_origen=Path(par["cuarteles"]).name, cuarteles_omitidos=par.get("cuarteles_omitidos") or [],
        fuentes=dict(ndvi=Path(a.ndvi).name, rgb=Path(a.rgb).name, dsm=Path(par["dsm"]).name),
        cuarteles=cuarteles, arboles=arboles, faltas=faltas, hileras=hileras, recortes=recs)
    with open(dv / "datos.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    shutil.copy(RAIZ / "plantillas" / "visor_nogal" / "index.html", dv / "index.html")
    print(f"Visor listo en {dv}")


if __name__ == "__main__":
    main()
