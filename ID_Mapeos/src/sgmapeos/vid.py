"""Pipeline de viñedo: NDVI solo de la canopia (camino corto).

Máscara de clases (mascara.tif):
    0 = sin dato / fuera de cuarteles
    1 = suelo (no vegetado, dentro de la franja o en el interfilar)
    2 = maleza en el interfilar (vegetado, fuera de la franja de hilera)
    3 = canopia (vegetado, dentro de la franja de hilera)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
from rasterio import features
from scipy import ndimage as ndi
from shapely.geometry import LineString

from .segmentacion.hileras import Hileras, detectar_hileras, umbral_vegetacion
from .zonal.cuarteles import rasterizar, resumen_ndvi

SIN_DATO, SUELO, MALEZA, CANOPIA = 0, 1, 2, 3


@dataclass
class ResultadoVid:
    umbral: float
    cuarteles: gpd.GeoDataFrame
    lab_cuartel: np.ndarray            # int16, n.º de cuartel por píxel
    franja: np.ndarray                 # int32, id global de hilera por píxel (0 = interfilar)
    mascara: np.ndarray                # uint8, ver docstring del módulo
    ndvi_canopia: np.ndarray           # float32, NaN fuera de canopia
    vigor_suave: np.ndarray            # float32, NDVI suavizado dentro de canopia
    vigor_clases: np.ndarray           # uint8, 0 = sin dato, 1..n clases
    cortes_vigor: list
    tabla: list = field(default_factory=list)          # una fila por cuartel
    hileras_gdf: gpd.GeoDataFrame | None = None        # línea central por hilera
    hileras: dict = field(default_factory=dict)        # cuartel -> Hileras


def _coords(rr, cc, grilla):
    t = grilla.transform
    return t.c + (cc + 0.5) * t.a, t.f + (rr + 0.5) * t.e


def procesar_cuartel(ndvi, veg, sel, poligono, grilla, cfg_h) -> tuple[Hileras, list]:
    """Detecta hileras en un cuartel. `sel` = máscara booleana de píxeles válidos del cuartel."""
    rr, cc = np.nonzero(sel)
    xa, ya = _coords(rr, cc, grilla)
    v = veg[rr, cc]
    hil = detectar_hileras(xa[v], ya[v], xa, ya, cfg_h, grilla.px)
    lineas = []
    for k, xy in enumerate(hil.lineas_xy()):
        geom = LineString(xy).intersection(poligono)
        if geom.is_empty or geom.length < cfg_h["largo_min_hilera_m"]:
            continue
        lineas.append((k, geom))
    return hil, lineas


def suavizar_en_mascara(v: np.ndarray, m: np.ndarray, sigma_px: float) -> np.ndarray:
    """Suavizado gaussiano normalizado: solo promedia píxeles de la máscara."""
    a = np.where(m, v, 0).astype("float32")
    num = ndi.gaussian_filter(a, sigma_px)
    den = ndi.gaussian_filter(m.astype("float32"), sigma_px)
    out = np.where(m & (den > 1e-3), num / np.maximum(den, 1e-6), np.nan)
    return out.astype("float32")


def clases_vigor(vs: np.ndarray, cfg_v: dict) -> tuple[np.ndarray, list]:
    ok = np.isfinite(vs)
    if cfg_v.get("metodo", "cuantiles") == "fijo":
        cortes = list(cfg_v["cortes_fijos"])
    else:
        n = cfg_v["n_clases"]
        cortes = [float(c) for c in np.quantile(vs[ok], np.arange(1, n) / n)]
    cl = np.zeros(vs.shape, "uint8")
    cl[ok] = (np.digitize(vs[ok], cortes) + 1).astype("uint8")
    return cl, cortes


def procesar_vid(ndvi: np.ndarray, grilla, cuarteles: gpd.GeoDataFrame, cfg: dict,
                 log=print) -> ResultadoVid:
    cfg_s, cfg_h, cfg_v = cfg["segmentacion"], cfg["hileras"], cfg["clases_vigor"]
    valido = np.isfinite(ndvi)
    lab = rasterizar(cuarteles, grilla)
    dentro = valido & (lab > 0)

    umbral = umbral_vegetacion(ndvi[dentro], cfg_s.get("ndvi_min_canopia"))
    log(f"Umbral NDVI de vegetación: {umbral:.3f} "
        f"({'fijo' if cfg_s.get('ndvi_min_canopia') is not None else 'Otsu'})")
    veg = dentro & (ndvi > umbral)

    franja = np.zeros(ndvi.shape, "int32")
    filas_hil, todas = [], {}
    gid = 0
    for _, fila in cuarteles.iterrows():
        c = int(fila["cuartel"])
        sel_full = dentro & (lab == c)
        if not sel_full.any():
            log(f"Cuartel {c}: sin píxeles válidos, se omite.")
            continue
        rs, cs = np.nonzero(sel_full.any(axis=1))[0], np.nonzero(sel_full.any(axis=0))[0]
        sl = (slice(rs[0], rs[-1] + 1), slice(cs[0], cs[-1] + 1))
        sub = grilla.__class__(grilla.transform * grilla.transform.translation(cs[0], rs[0]),
                               grilla.crs, rs[-1] + 1 - rs[0], cs[-1] + 1 - cs[0])
        hil, lineas = procesar_cuartel(ndvi[sl], veg[sl], sel_full[sl], fila.geometry, sub, cfg_h)
        todas[c] = hil
        formas = []
        for n_h, (k, geom) in enumerate(lineas, start=1):
            gid += 1
            filas_hil.append(dict(cuartel=c, hilera=n_h, id=gid, largo_m=geom.length, geometry=geom))
            banda = geom.buffer(hil.ancho_franja_m / 2, cap_style="flat").intersection(fila.geometry)
            formas.append((banda, gid))
        if formas:
            fr = features.rasterize(formas, out_shape=sel_full[sl].shape, transform=sub.transform,
                                    fill=0, dtype="int32")
            franja[sl] = np.where(sel_full[sl] & (franja[sl] == 0), fr, franja[sl])
        log(f"Cuartel {c}: {len(lineas)} hileras, distancia {hil.distancia_m:.2f} m, "
            f"azimut {hil.azimut:.1f}°, franja {hil.ancho_franja_m:.2f} m "
            f"(FWHM {hil.info['fwhm_m']:.2f} m)")

    en_franja = franja > 0
    mascara = np.zeros(ndvi.shape, "uint8")
    mascara[dentro] = SUELO
    mascara[veg & ~en_franja] = MALEZA
    mascara[veg & en_franja] = CANOPIA
    canopia = mascara == CANOPIA

    ndvi_can = np.where(canopia, ndvi, np.nan).astype("float32")
    sigma = cfg_v["suavizado_m"] / 2 / grilla.px
    vs = suavizar_en_mascara(ndvi, canopia, sigma)
    cl, cortes = clases_vigor(vs, cfg_v)

    hgdf = gpd.GeoDataFrame(filas_hil, geometry="geometry", crs=grilla.crs) if filas_hil else None

    # tabla por cuartel
    px2 = grilla.px ** 2
    tabla = []
    for _, fila in cuarteles.iterrows():
        c = int(fila["cuartel"])
        if c not in todas:
            continue
        h = todas[c]
        m = lab == c
        n_val = int((m & valido).sum())
        n_can = int((m & canopia).sum())
        inter = m & valido & ~en_franja
        n_int = int(inter.sum())
        r = dict(cuartel=c,
                 superficie_ha=fila.geometry.area / 1e4,
                 superficie_con_dato_ha=n_val * px2 / 1e4,
                 n_hileras=int(sum(1 for f in filas_hil if f["cuartel"] == c)),
                 distancia_hileras_m=h.distancia_m,
                 orientacion_azimut_deg=h.azimut,
                 ancho_franja_m=h.ancho_franja_m,
                 umbral_ndvi=umbral,
                 cobertura_canopia_pct=100 * n_can / max(n_val, 1),
                 maleza_interfilar_pct=100 * int((inter & veg).sum()) / max(n_int, 1))
        r.update(resumen_ndvi(ndvi[m & canopia], "ndvi_canopia"))
        r.update(resumen_ndvi(ndvi[m & valido], "ndvi_sin_filtrar"))
        r.update(resumen_ndvi(ndvi[inter], "ndvi_interfilar"))
        r["ndvi_ruido_quitado"] = r["ndvi_canopia_media"] - r["ndvi_sin_filtrar_media"]
        tabla.append(r)

    return ResultadoVid(umbral, cuarteles, lab, franja, mascara, ndvi_can, vs, cl, cortes,
                        tabla, hgdf, todas)
