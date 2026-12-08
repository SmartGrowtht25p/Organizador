"""Cuarteles: lectura de cuarteles.gpkg, separación automática por callejones y estadísticas."""
from __future__ import annotations

import numpy as np
import geopandas as gpd
from rasterio import features
from rasterio.transform import Affine
from scipy import ndimage as ndi
from shapely.geometry import shape
from skimage.morphology import disk


# ------------------------------------------------------------------ lectura
def leer_cuarteles(ruta, crs) -> gpd.GeoDataFrame:
    """Lee un gpkg de cuarteles, lo pasa al CRS de trabajo y asegura el campo `cuartel`."""
    g = gpd.read_file(ruta).to_crs(crs)
    if "cuartel" not in g.columns:
        g["cuartel"] = np.arange(1, len(g) + 1)
    return g[["cuartel", "geometry"]].reset_index(drop=True)


def rasterizar(g: gpd.GeoDataFrame, grilla) -> np.ndarray:
    """Ráster int16 con el número de cuartel (0 = fuera)."""
    return features.rasterize(
        ((geom, int(c)) for geom, c in zip(g.geometry, g["cuartel"])),
        out_shape=(grilla.alto, grilla.ancho), transform=grilla.transform,
        fill=0, dtype="int16")


# ------------------------------------------------------- separación automática
def _bloques(a: np.ndarray, f: int) -> np.ndarray:
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    return a[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))


def _huecos(frac, peso, umbral_hueco, umbral_cultivo, peso_min):
    """Tramos internos (con cultivo a ambos lados) donde la fracción cultivada es baja."""
    ok = peso >= peso_min
    cult = ok & (frac >= umbral_cultivo)
    if cult.sum() < 2:
        return []
    i_ini, i_fin = np.flatnonzero(cult)[[0, -1]]
    bajo = (frac < umbral_hueco) | ~ok
    out, i = [], i_ini
    while i <= i_fin:
        if bajo[i]:
            j = i
            while j <= i_fin and bajo[j]:
                j += 1
            out.append((i, j))          # [i, j)
            i = j
        else:
            i += 1
    return out


def cuarteles_automaticos(veg: np.ndarray, valido: np.ndarray, grilla, n: int,
                          cfg: dict) -> tuple[gpd.GeoDataFrame, dict]:
    """Separa `n` cuarteles cortando por los n-1 callejones (huecos sin vegetación) más anchos.

    Trabaja en una grilla gruesa (`cfg['resolucion_m']`). Los callejones pueden estar
    inclinados: se busca el ángulo (respecto del norte) que mejor los alinea.
    Devuelve el GeoDataFrame (campo `cuartel`, 1..n de izquierda a derecha) y un dict de diagnóstico.
    """
    px = grilla.px
    f = max(1, int(round(cfg["resolucion_m"] / px)))
    res = f * px
    dens = _bloques(veg.astype("float32"), f)
    val = _bloques(valido.astype("float32"), f)
    sig = cfg["ventana_densidad_m"] / res
    num = ndi.gaussian_filter(dens * val, sig)
    den = ndi.gaussian_filter(val, sig)
    dsuave = np.where(den > 0.05, num / np.maximum(den, 1e-6), 0)
    cult = (dsuave >= cfg["densidad_min"]) & (val > 0.5)
    r_ap = int(round(cfg["apertura_m"] / res))
    if r_ap > 0:
        cult = ndi.binary_opening(cult, disk(r_ap))

    h, w = cult.shape
    yy, xx = np.mgrid[0:h, 0:w]
    x = (xx + 0.5) * res
    y = -(yy + 0.5) * res
    ok = val > 0.5
    xo, yo, co = x[ok], y[ok], cult[ok]

    mejor = None
    for az in np.arange(cfg["angulo_callejon_rango"][0], cfg["angulo_callejon_rango"][1] + 1e-9,
                        cfg["angulo_callejon_paso"]):
        a = np.deg2rad(az)
        u = xo * np.cos(a) - yo * np.sin(a)
        u0 = u.min()
        iu = ((u - u0) / res).astype(int)
        nb = iu.max() + 1
        pt = np.bincount(iu, minlength=nb).astype(float)
        pc = np.bincount(iu, weights=co.astype(float), minlength=nb)
        frac = np.where(pt > 0, pc / np.maximum(pt, 1), 0)
        frac = ndi.uniform_filter1d(frac, max(1, int(round(cfg["suavizado_perfil_m"] / res))))
        hs = _huecos(frac, pt, cfg["umbral_hueco"], cfg["umbral_cultivo"],
                     cfg["peso_min_frac"] * np.median(pt[pt > 0]))
        hs = [hh for hh in hs if (hh[1] - hh[0]) * res >= cfg["ancho_callejon_min_m"]]
        hs = sorted(hs, key=lambda hh: hh[1] - hh[0], reverse=True)[:n - 1]
        puntaje = sum((hh[1] - hh[0]) for hh in hs) if len(hs) == n - 1 else -1
        if mejor is None or puntaje > mejor[0]:
            mejor = (puntaje, az, u0, hs)
    puntaje, az, u0, hs = mejor
    if puntaje < 0:
        raise RuntimeError(f"No se encontraron {n - 1} callejones. Dibujá cuarteles.gpkg en QGIS "
                           "o revisá los parámetros de `cuarteles` en la config.")
    cortes = sorted(((hh[0] + hh[1]) / 2 * res + u0) for hh in hs)

    a = np.deg2rad(az)
    u_all = x * np.cos(a) - y * np.sin(a)
    franja = np.searchsorted(np.array(cortes), u_all)          # 0..n-1
    t_grueso = Affine(grilla.transform.a * f, 0, grilla.transform.c,
                      0, grilla.transform.e * f, grilla.transform.f)
    r_ce = int(round(cfg["cierre_m"] / res))
    geoms = []
    for k in range(n):
        m = cult & (franja == k)
        lab, nl = ndi.label(m)
        if nl == 0:
            raise RuntimeError(f"Cuartel {k + 1}: sin zona cultivada.")
        tam = ndi.sum(m, lab, range(1, nl + 1))
        m = lab == (1 + int(np.argmax(tam)))
        if r_ce > 0:
            m = ndi.binary_closing(np.pad(m, r_ce), disk(r_ce))[r_ce:-r_ce, r_ce:-r_ce] & (franja == k)
        m = ndi.binary_fill_holes(m)
        polis = [shape(gj) for gj, v in features.shapes(m.astype("uint8"), mask=m, transform=t_grueso)
                 if v == 1]
        p = max(polis, key=lambda p: p.area).simplify(cfg["simplificar_m"])
        geoms.append(p)
    g = gpd.GeoDataFrame({"cuartel": np.arange(1, n + 1)}, geometry=geoms, crs=grilla.crs)
    # numerar de izquierda a derecha (oeste → este)
    g = g.iloc[np.argsort([p.centroid.x for p in g.geometry])].reset_index(drop=True)
    g["cuartel"] = np.arange(1, n + 1)
    g["origen"] = "automatico"
    diag = dict(angulo_callejones=float(az), anchos_callejones_m=[float((hh[1] - hh[0]) * res) for hh in hs])
    return g, diag


# -------------------------------------------------------------- estadísticas
def resumen_ndvi(v: np.ndarray, prefijo: str) -> dict:
    v = v[np.isfinite(v)]
    if v.size == 0:
        return {f"{prefijo}_{k}": np.nan for k in ("media", "mediana", "p10", "p90", "desvio")}
    p10, p50, p90 = np.percentile(v, [10, 50, 90])
    return {f"{prefijo}_media": float(v.mean()), f"{prefijo}_mediana": float(p50),
            f"{prefijo}_p10": float(p10), f"{prefijo}_p90": float(p90),
            f"{prefijo}_desvio": float(v.std())}
