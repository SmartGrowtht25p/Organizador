"""Árboles a partir del DSM: terreno (DTM), altura de copa (CHM), picos y copas.

Todo en una grilla métrica (`Grilla`), parámetros de config/cultivos/nogal.yaml.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from scipy.interpolate import griddata
from skimage.feature import peak_local_max
from skimage.segmentation import watershed


def dtm_desde_dsm(dsm: np.ndarray, ndvi: np.ndarray, px: float, cfg: dict, log=print) -> np.ndarray:
    """Modelo de terreno: cota del suelo desnudo (NDVI bajo) por bloques, sin outliers, interpolada.

    Supone que entre hileras se ve suelo (vale para nogal/frutales en marco abierto).
    """
    f = max(1, int(round(cfg["bloque_m"] / px)))
    H, W = dsm.shape[0] // f, dsm.shape[1] // f
    d = dsm[:H * f, :W * f]
    suelo = np.isfinite(d) & np.isfinite(ndvi[:H * f, :W * f]) & (ndvi[:H * f, :W * f] < cfg["ndvi_max_suelo"])
    bloques = np.where(suelo, d, np.nan).reshape(H, f, W, f).transpose(0, 2, 1, 3).reshape(H, W, f * f)
    frac = suelo.reshape(H, f, W, f).mean(axis=(1, 3))
    ok = frac >= cfg["min_frac_suelo"]
    cota = np.full((H, W), np.nan, "float32")
    with np.errstate(all="ignore"):
        cota[ok] = np.nanpercentile(bloques[ok], cfg["percentil_bloque"], axis=1)
    ok &= np.isfinite(cota)

    # outliers: bloques claramente más altos que su entorno (arbustos, montículos, techos)
    v = max(3, int(round(cfg["ventana_outlier_m"] / (f * px))) | 1)
    rel = np.where(ok, cota, np.nan)
    ref = ndi.generic_filter(rel, _p30, size=v, mode="nearest")
    malo = ok & np.isfinite(ref) & (cota > ref + cfg["outlier_m"])
    ok &= ~malo
    log(f"DTM: {ok.sum()} bloques de suelo de {f * px:.1f} m ({100 * ok.mean():.0f} %), "
        f"{malo.sum()} descartados por altos")
    if ok.sum() < 10:
        raise RuntimeError("No hay suficiente suelo visible para armar el terreno (DTM).")

    yy, xx = np.nonzero(ok)
    gy, gx = np.mgrid[0:H, 0:W]
    dt = griddata((yy, xx), cota[ok], (gy, gx), method="linear")
    nn = griddata((yy, xx), cota[ok], (gy, gx), method="nearest")
    dt = np.where(np.isfinite(dt), dt, nn)
    dt = ndi.gaussian_filter(dt, cfg["suavizado_m"] / (f * px))

    # a la grilla fina (interpolación bilineal entre centros de bloque)
    r = (np.arange(dsm.shape[0]) + 0.5) / f - 0.5
    c = (np.arange(dsm.shape[1]) + 0.5) / f - 0.5
    rr, cc = np.meshgrid(r, c, indexing="ij")
    out = ndi.map_coordinates(dt, [rr, cc], order=1, mode="nearest").astype("float32")
    out[~np.isfinite(dsm)] = np.nan
    return out


def _p30(x):
    x = x[np.isfinite(x)]
    return np.percentile(x, 30) if x.size else np.nan


def suavizar(chm: np.ndarray, sigma_px: float) -> np.ndarray:
    return ndi.gaussian_filter(np.nan_to_num(chm, nan=0.0), sigma_px).astype("float32")


def picos(chm_s: np.ndarray, mascara: np.ndarray, sep_min_px: int, altura_min: float) -> np.ndarray:
    """Máximos locales del CHM suavizado dentro de la máscara (filas, columnas)."""
    return peak_local_max(np.where(mascara, chm_s, 0), min_distance=max(1, sep_min_px),
                          threshold_abs=altura_min, exclude_border=False)


def copas(chm_s: np.ndarray, mascara: np.ndarray, rc: np.ndarray, ids: np.ndarray) -> np.ndarray:
    """Watershed sobre −CHM con una semilla por árbol: ráster int32 con el id del árbol (0 = sin copa)."""
    sem = np.zeros(chm_s.shape, "int32")
    sem[rc[:, 0], rc[:, 1]] = ids
    return watershed(-chm_s, sem, mask=mascara).astype("int32")
