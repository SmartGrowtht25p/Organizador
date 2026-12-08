#!/usr/bin/env python
"""Arma el visor de análisis (página HTML + capas livianas + datos) de un vuelo de viñedo ya procesado.

Uso:
    python scripts/exportar_visor.py --ndvi NDVI.tif --rgb RGB.tif --salida <carpeta del vuelo>
        [--cuarteles cuarteles.gpkg] [--resolucion-vista 0.25]

Lee lo que dejó procesar_vid.py en 03_analisis/ (mascara.tif, ndvi_canopia.tif, vigor_clases.tif,
hileras.gpkg, tabla_cuarteles.csv, parametros_corrida.yaml) y escribe 03_analisis/visor/:
index.html (copiado de plantillas/visor/), capas .jpg/.webp/.png a `resolucion-vista` m/px y datos.json
(histogramas exactos a la resolución de proceso, estadísticas por cuartel y por hilera, recortes de control).
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from matplotlib import colormaps
from PIL import Image
from rasterio import features

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sgmapeos.config import cargar_yaml  # noqa: E402
from sgmapeos.io.raster import Grilla, leer_ndvi, leer_rgb_en_grilla, leer_rgb_ventana  # noqa: E402
from sgmapeos.reportes.mapas import reducir, ventanas_control  # noqa: E402
from sgmapeos.zonal.cuarteles import leer_cuarteles, rasterizar  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
BINS = np.round(np.arange(-0.2, 0.9001, 0.01), 2)       # bordes de histograma NDVI
COL_CLASE = {1: (196, 170, 130), 2: (214, 51, 180), 3: (22, 160, 120)}


def q8(v):
    """NDVI → 1..255 (0 = sin dato). Decodificar: (q-1)/254*1.1-0.2."""
    out = np.zeros(v.shape, "uint8")
    ok = np.isfinite(v)
    out[ok] = (1 + np.round((np.clip(v[ok], -0.2, 0.9) + 0.2) / 1.1 * 254)).astype("uint8")
    return out


def colorear(v, vmin, vmax, paleta):
    cm = colormaps[paleta]
    ok = np.isfinite(v)
    rgba = (cm(np.clip((np.nan_to_num(v) - vmin) / (vmax - vmin), 0, 1)) * 255).astype("uint8")
    rgba[..., 3] = np.where(ok, 255, 0)
    return rgba


def hist(v):
    return np.histogram(v[np.isfinite(v)], bins=BINS)[0].astype(int).tolist()


def guardar_img(arr, ruta, **kw):
    Image.fromarray(arr).save(ruta, **kw)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ndvi", required=True)
    ap.add_argument("--rgb", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--cuarteles")
    ap.add_argument("--resolucion-vista", type=float, default=0.25)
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
    with rasterio.open(an / "mascara.tif") as s:
        masc = s.read(1)
    with rasterio.open(an / "ndvi_canopia.tif") as s:
        ncan = s.read(1)
    with rasterio.open(an / "vigor_clases.tif") as s:
        vig = s.read(1)
    assert masc.shape == ndvi.shape, "La grilla de 03_analisis no coincide: volver a correr procesar_vid.py"

    ruta_cu = Path(a.cuarteles) if a.cuarteles else (
        finca_dir / "limites" / "cuarteles.gpkg" if (finca_dir / "limites" / "cuarteles.gpkg").exists()
        else an / "cuarteles_auto.gpkg")
    cu = leer_cuarteles(ruta_cu, g.crs)
    lab = rasterizar(cu, g)
    with open(an / "tabla_cuarteles.csv", encoding="utf-8") as f:
        tabla = [{k: (float(v) if k != "cuartel" else int(v)) for k, v in r.items()} for r in csv.DictReader(f)]
    ancho = {r["cuartel"]: r["ancho_franja_m"] for r in tabla}

    import geopandas as gpd
    hil = gpd.read_file(an / "hileras.gpkg").to_crs(g.crs)

    # ---- capas de vista
    fv = max(1, int(round(a.resolucion_vista / g.px)))
    H, W = g.alto // fv, g.ancho // fv
    gv = Grilla(g.transform * g.transform.scale(fv), g.crs, H, W)
    print(f"Capas de vista {W}×{H} px a {gv.px:.2f} m…", flush=True)
    rgb = leer_rgb_en_grilla(a.rgb, gv)
    guardar_img(rgb, dv / "rgb.jpg", quality=82)
    nd_v = reducir(ndvi, fv)
    guardar_img(colorear(nd_v, vmin, vmax, paleta), dv / "ndvi.webp", quality=88)
    can_v = reducir(ncan, fv)
    guardar_img(colorear(can_v, vmin, vmax, paleta), dv / "canopia.webp", quality=88)
    m_v = reducir(masc, fv, modo="moda")
    rgba = np.zeros((H, W, 4), "uint8")
    for k, c in COL_CLASE.items():
        rgba[m_v == k] = (*c, 255)
    guardar_img(rgba, dv / "mascara.png", optimize=True)
    vig_v = reducir(vig, fv, modo="moda")
    cols = [tuple(int(estilo["clases_vigor"]["colores"][n][i:i + 2], 16) for i in (1, 3, 5))
            for n in ("bajo", "medio", "alto")]
    rgba = np.zeros((H, W, 4), "uint8")
    for k, c in enumerate(cols, start=1):
        rgba[vig_v == k] = (*c, 255)
    guardar_img(rgba, dv / "vigor.png", optimize=True)

    # datos por píxel de vista (lossless): R ndvi, G ndvi canopia, B % canopia ; R2 % maleza, G2 cuartel, B2 vigor
    frac = lambda k: reducir((masc == k).astype("float32"), fv)  # noqa: E731
    lab_v = reducir(lab, fv, modo="primero")
    d1 = np.dstack([q8(nd_v), q8(can_v), np.round(frac(3) * 250).astype("uint8"),
                    np.full((H, W), 255, "uint8")])
    d2 = np.dstack([np.round(frac(2) * 250).astype("uint8"), lab_v.astype("uint8"), vig_v.astype("uint8"),
                    np.full((H, W), 255, "uint8")])
    guardar_img(d1, dv / "datos1.png", optimize=True)
    guardar_img(d2, dv / "datos2.png", optimize=True)

    # ---- histogramas exactos (resolución de proceso) por cuartel y finca
    print("Histogramas y estadísticas…", flush=True)
    t = gv.transform
    a_px = lambda x, y: [round((x - t.c) / t.a, 1), round((y - t.f) / t.e, 1)]  # noqa: E731
    cuart = []
    for c in [0] + [int(x) for x in cu["cuartel"]]:
        m = (lab > 0) if c == 0 else (lab == c)
        h = {str(k): hist(np.where(m & (masc == k), ndvi, np.nan)) for k in (1, 2, 3)}
        n_cls = {str(k): int((m & (masc == k)).sum()) for k in (1, 2, 3)}
        vig_n = [int((m & (vig == k)).sum()) for k in (1, 2, 3)]
        item = dict(cuartel=c, hist=h, n=n_cls, vigor=vig_n)
        if c:
            geom = cu.loc[cu["cuartel"] == c, "geometry"].iloc[0]
            polys = getattr(geom, "geoms", [geom])
            item["poligono"] = [[a_px(x, y) for x, y in p.exterior.coords] for p in polys]
            item["tabla"] = next(r for r in tabla if r["cuartel"] == c)
        cuart.append(item)

    # ---- por hilera: NDVI de canopia y cobertura dentro de la franja
    formas = ((r.geometry.buffer(ancho[int(r.cuartel)] / 2, cap_style="flat"), int(r.id))
              for r in hil.itertuples())
    fr = features.rasterize(formas, out_shape=ndvi.shape, transform=g.transform, fill=0, dtype="int32")
    ids = fr.ravel()
    sel = ids > 0
    n_band = np.bincount(ids[sel], minlength=hil["id"].max() + 1)
    can = sel & (masc.ravel() == 3)
    n_can = np.bincount(ids[can], minlength=len(n_band))
    s_can = np.bincount(ids[can], weights=ndvi.ravel()[can], minlength=len(n_band))
    hileras = []
    for r in hil.itertuples():
        i = int(r.id)
        geoms = getattr(r.geometry, "geoms", [r.geometry])
        hileras.append(dict(id=i, cuartel=int(r.cuartel), hilera=int(r.hilera), largo_m=round(r.largo_m, 1),
                            ndvi=round(s_can[i] / n_can[i], 3) if n_can[i] else None,
                            cobertura=round(n_can[i] / n_band[i], 3) if n_band[i] else None,
                            linea=[[a_px(x, y) for x, y in gg.simplify(0.3).coords] for gg in geoms]))
    del fr, ids

    # ---- recortes de control
    print("Recortes de control…", flush=True)
    recs = []
    for fila, sl, ext in ventanas_control(cu, g, 20.0):
        c = int(fila["cuartel"])
        img, _ = leer_rgb_ventana(a.rgb, (ext[0], ext[2], ext[1], ext[3]), g.crs, 0.02)
        guardar_img(img, dv / f"recorte_{c}.jpg", quality=85)
        mm = masc[sl]
        ov = np.zeros((*mm.shape, 4), "uint8")
        for k, col in COL_CLASE.items():
            if k > 1:
                ov[mm == k] = (*col, 255)
        guardar_img(ov, dv / f"recorte_{c}_mascara.png", optimize=True)
        nv = ndvi[sl]
        recs.append(dict(cuartel=c, ext=[round(e, 2) for e in ext], lado_m=20,
                         hist={str(k): hist(np.where(mm == k, nv, np.nan)) for k in (1, 2, 3)},
                         n={str(k): int((mm == k).sum()) for k in (1, 2, 3)}))

    lut = (colormaps[paleta](np.linspace(0, 1, 64))[:, :3] * 255).astype(int).tolist()
    datos = dict(
        finca=finca_dir.name.replace("_", " ").title(), cliente=finca_dir.parent.name,
        fecha_vuelo=str(meta_p.get("fecha_vuelo") or vuelo.name.split("_")[0]),
        generado=str(date.today()), crs=str(g.crs), px_proceso_m=g.px, px_vista_m=gv.px,
        ancho=W, alto=H, xmin=t.c, ymax=t.f, umbral_ndvi=par["umbral_ndvi"],
        cortes_vigor=par["cortes_vigor"], metodo_vigor=par["config"]["clases_vigor"]["metodo"],
        cuarteles_origen="automático (cuarteles_auto.gpkg)" if ruta_cu.name == "cuarteles_auto.gpkg"
        else ruta_cu.name,
        rango_ndvi=[vmin, vmax], paleta=lut, bins=BINS.tolist(),
        fuentes=dict(ndvi=Path(a.ndvi).name, rgb=Path(a.rgb).name),
        cuarteles=cuart, hileras=hileras, recortes=recs)
    with open(dv / "datos.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    shutil.copy(RAIZ / "plantillas" / "visor" / "index.html", dv / "index.html")
    print(f"Visor listo en {dv}")


if __name__ == "__main__":
    main()
