"""Detección de hileras (viñedo / cultivos en línea) sobre una máscara de vegetación.

Convenciones
------------
- Coordenadas métricas (x este, y norte), en metros.
- Orientación de hileras = azimut en grados (0 = norte, sentido horario), en [0, 180).
- Para un azimut θ: t = coordenada A LO LARGO de la hilera, s = coordenada PERPENDICULAR.
      s =  x·cosθ − y·senθ        t = x·senθ + y·cosθ
      x =  s·cosθ + t·senθ        y = −s·senθ + t·cosθ
Todos los parámetros vienen de config (sección `hileras` de config/cultivos/vid.yaml).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter, uniform_filter1d
from scipy.signal import find_peaks
from skimage.filters import threshold_otsu


# --------------------------------------------------------------------- umbral
def umbral_vegetacion(ndvi: np.ndarray, fijo: float | None = None,
                      max_muestras: int = 2_000_000, semilla: int = 0) -> float:
    """Umbral NDVI de vegetación: fijo (config) u Otsu sobre los píxeles válidos."""
    if fijo is not None:
        return float(fijo)
    v = ndvi[np.isfinite(ndvi)]
    if v.size > max_muestras:
        v = np.random.default_rng(semilla).choice(v, max_muestras, replace=False)
    return float(threshold_otsu(v))


# ----------------------------------------------------------------- geometría
def _st(x, y, az_deg):
    a = np.deg2rad(az_deg)
    c, s_ = np.cos(a), np.sin(a)
    return x * c - y * s_, x * s_ + y * c


def st_a_xy(s, t, az_deg):
    a = np.deg2rad(az_deg)
    c, s_ = np.cos(a), np.sin(a)
    return s * c + t * s_, -s * s_ + t * c


def _perfil(s, bin_m, s0, n):
    idx = np.floor((s - s0) / bin_m).astype(np.int64)
    ok = (idx >= 0) & (idx < n)
    return np.bincount(idx[ok], minlength=n).astype("float64")


# ---------------------------------------------------------------- orientación
def orientacion_hileras(xv, yv, bin_m: float, pasa_altos_m: float,
                        paso_grueso: float = 1.0, paso_fino: float = 0.1) -> float:
    """Azimut (°) que maximiza la varianza del perfil perpendicular (pasa-altos)."""
    r = np.hypot(xv, yv).max() + 1
    n = int(np.ceil(2 * r / bin_m))
    ventana = max(3, int(round(pasa_altos_m / bin_m)))

    def puntaje(az):
        s, _ = _st(xv, yv, az)
        p = _perfil(s, bin_m, -r, n)
        p = p - uniform_filter1d(p, ventana, mode="nearest")
        return float(np.var(p))

    gruesos = np.arange(0, 180, paso_grueso)
    pg = np.array([puntaje(a) for a in gruesos])
    a0 = gruesos[np.argmax(pg)]
    finos = a0 + np.arange(-paso_grueso, paso_grueso + 1e-9, paso_fino)
    pf = np.array([puntaje(a) for a in finos])
    return float(np.mod(finos[np.argmax(pf)], 180))


def orientaciones_candidatas(xv, yv, xa, ya, cfg: dict, bin_m: float, n: int = 6) -> list:
    """Azimutes (°) con el perfil perpendicular más marcado (máximos locales, de mayor a menor puntaje)."""
    x0, y0 = float(np.mean(xa)), float(np.mean(ya))
    xv, yv = xv - x0, yv - y0
    m = min(cfg["max_muestras_orientacion"], xv.size)
    i = np.random.default_rng(0).choice(xv.size, m, replace=False)
    xv, yv = xv[i], yv[i]
    r = np.hypot(xv, yv).max() + 1
    nb = int(np.ceil(2 * r / bin_m))
    ventana = max(3, int(round(cfg["pasa_altos_m"] / bin_m)))

    def puntaje(az):
        p = _perfil(_st(xv, yv, az)[0], bin_m, -r, nb)
        return float(np.var(p - uniform_filter1d(p, ventana, mode="nearest")))

    g = np.arange(0, 180, cfg["paso_angulo_grueso"])
    pg = np.array([puntaje(a) for a in g])
    loc = np.flatnonzero((pg >= np.roll(pg, 1)) & (pg >= np.roll(pg, -1)))
    loc = loc[np.argsort(-pg[loc])][:n]
    out = []
    for a0 in g[loc]:
        f = a0 + np.arange(-cfg["paso_angulo_grueso"], cfg["paso_angulo_grueso"] + 1e-9, cfg["paso_angulo_fino"])
        out.append(float(np.mod(f[int(np.argmax([puntaje(a) for a in f]))], 180)))
    return out


# ---------------------------------------------------------- perfil fraccional
def perfil_fraccion(s_veg, s_val, bin_m, s0, n, suavizado_m):
    """Fracción vegetada por franja de s (normaliza por la forma del cuartel)."""
    pv = _perfil(s_veg, bin_m, s0, n)
    pt = _perfil(s_val, bin_m, s0, n)
    sig = max(suavizado_m / bin_m, 0.5)
    pv = gaussian_filter1d(pv, sig)
    pt = gaussian_filter1d(pt, sig)
    f = np.where(pt > 0, pv / np.maximum(pt, 1e-9), 0.0)
    return f, pt


def distancia_entre_hileras(frac, peso, bin_m, rango_m, pasa_altos_m) -> float:
    """Distancia entre hileras: pico más alto de la autocorrelación del perfil (pasa-altos)
    dentro de `rango_m`, con refinamiento parabólico."""
    ok = peso > 0.2 * np.median(peso[peso > 0])
    p = frac - uniform_filter1d(frac, max(3, int(round(pasa_altos_m / bin_m))), mode="nearest")
    p = np.where(ok, p, 0.0)
    n = len(p)
    f = np.fft.rfft(p, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    ac /= ac[0] if ac[0] else 1
    lo, hi = int(rango_m[0] / bin_m), min(int(rango_m[1] / bin_m), n - 2)
    picos, _ = find_peaks(ac[:hi + 1])
    picos = picos[picos >= lo]
    if picos.size == 0:
        raise RuntimeError("No se encontró periodicidad de hileras en el rango "
                           f"{rango_m} m; fijar `hileras.distancia_m` en la config.")
    k = int(picos[np.argmax(ac[picos])])
    return float(_parabola(ac, k) * bin_m)


def _parabola(p, k):
    """Posición sub-bin del máximo en k (acotada a ±0.5 bin)."""
    if 0 < k < len(p) - 1:
        y0, y1, y2 = p[k - 1], p[k], p[k + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            return k + float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5))
    return float(k)


def ancho_a_media_altura(frac, centros_idx, medio_periodo_bins) -> float:
    """Ancho a media altura (en bins) del pico medio de las hileras."""
    w = int(medio_periodo_bins)
    pilas = [frac[c - w:c + w + 1] for c in centros_idx if c - w >= 0 and c + w + 1 <= len(frac)]
    if not pilas:
        return np.nan
    m = np.mean(pilas, axis=0)
    base, top = m.min(), m[w]
    mitad = base + (top - base) / 2
    izq = w
    while izq > 0 and m[izq] > mitad:
        izq -= 1
    der = w
    while der < len(m) - 1 and m[der] > mitad:
        der += 1
    return float(der - izq)


# ------------------------------------------------------------------ resultado
@dataclass
class Hileras:
    azimut: float                 # orientación de las hileras (°)
    distancia_m: float            # distancia entre hileras
    ancho_franja_m: float         # ancho total de la franja de hilera
    origen: tuple                 # (x0, y0) del sistema s/t
    centros_s: np.ndarray         # centro global de cada hilera (s, m)
    t_seg: np.ndarray             # centro de cada segmento a lo largo de la hilera (t, m)
    desvio: np.ndarray            # (n_hileras, n_seg) corrimiento del centro en cada segmento
    t_rango: tuple                # (tmin, tmax) del cuartel
    info: dict = field(default_factory=dict)

    def lineas_xy(self):
        """Lista de arrays (n, 2) con la línea central de cada hilera en coordenadas de mapa."""
        out = []
        t = np.concatenate([[self.t_rango[0]], self.t_seg, [self.t_rango[1]]])
        for k, s0 in enumerate(self.centros_s):
            d = self.desvio[k]
            d = np.concatenate([[d[0]], d, [d[-1]]])
            x, y = st_a_xy(s0 + d, t, self.azimut)
            out.append(np.column_stack([x + self.origen[0], y + self.origen[1]]))
        return out


# --------------------------------------------------------------- detección
def detectar_hileras(xv, yv, xa, ya, cfg: dict, bin_m: float) -> Hileras:
    """Detecta hileras a partir de coordenadas de píxeles vegetados (xv, yv) y de
    todos los píxeles válidos del cuartel (xa, ya), en metros (mapa).

    cfg = sección `hileras` del yaml.
    """
    x0, y0 = float(np.mean(xa)), float(np.mean(ya))
    xv, yv, xa, ya = xv - x0, yv - y0, xa - x0, ya - y0
    rng = np.random.default_rng(0)

    # 1) orientación
    az_cfg = cfg.get("orientacion", "auto")
    if az_cfg in (None, "auto"):
        m = cfg["max_muestras_orientacion"]
        idx = rng.choice(xv.size, min(m, xv.size), replace=False)
        az = orientacion_hileras(xv[idx], yv[idx], bin_m, cfg["pasa_altos_m"],
                                 cfg["paso_angulo_grueso"], cfg["paso_angulo_fino"])
    else:
        az = float(az_cfg) % 180

    sv, tv = _st(xv, yv, az)
    sa, ta = _st(xa, ya, az)
    s0 = sa.min() - 1
    n = int(np.ceil((sa.max() + 1 - s0) / bin_m))
    frac, peso = perfil_fraccion(sv, sa, bin_m, s0, n, cfg["suavizado_perfil_m"])

    # 2) distancia entre hileras
    d_cfg = cfg.get("distancia_m", "auto")
    if d_cfg in (None, "auto"):
        dist = distancia_entre_hileras(frac, peso, bin_m, cfg["rango_distancia_m"],
                                       cfg["pasa_altos_m"])
    else:
        dist = float(d_cfg)

    # 3) centros globales: picos del perfil perpendicular
    valido = peso > cfg["peso_min_frac"] * np.median(peso[peso > 0])
    fr = np.where(valido, frac, 0.0)
    rango = np.percentile(fr[valido], 95) - np.percentile(fr[valido], 5)
    picos, _ = find_peaks(fr, distance=max(1, int(cfg["sep_min_frac"] * dist / bin_m)),
                          prominence=cfg["prominencia_min_frac"] * rango)
    centros = np.array([_parabola(fr, k) for k in picos]) * bin_m + s0 + bin_m / 2

    # 4) ancho de la franja
    a_cfg = cfg.get("ancho_franja_m", "auto")
    fwhm = ancho_a_media_altura(fr, picos, 0.5 * dist / bin_m) * bin_m
    if a_cfg in (None, "auto"):
        lo, hi = cfg["ancho_franja_rango_m"]
        ancho = float(np.clip(fwhm if np.isfinite(fwhm) else lo, lo, hi))
    else:
        ancho = float(a_cfg)

    # 5) ajuste por segmentos a lo largo de la hilera
    seg = cfg["segmento_m"]
    tmin, tmax = float(ta.min()), float(ta.max())
    nseg = max(1, int(np.ceil((tmax - tmin) / seg)))
    bordes = np.linspace(tmin, tmax, nseg + 1)
    t_seg = 0.5 * (bordes[:-1] + bordes[1:])
    desv = np.full((len(centros), nseg), np.nan)
    tol = cfg["tolerancia_centro_frac"] * dist
    jv = np.clip(np.searchsorted(bordes, tv, side="right") - 1, 0, nseg - 1)
    ja = np.clip(np.searchsorted(bordes, ta, side="right") - 1, 0, nseg - 1)
    for j in range(nseg):
        fj, pj = perfil_fraccion(sv[jv == j], sa[ja == j], bin_m, s0, n, cfg["suavizado_perfil_m"])
        if pj.sum() == 0:
            continue
        pmin = cfg["peso_min_frac"] * np.median(pj[pj > 0])
        for k, c in enumerate(centros):
            i0 = int((c - tol - s0) / bin_m)
            i1 = int((c + tol - s0) / bin_m) + 1
            i0, i1 = max(i0, 1), min(i1, n - 1)
            if i1 <= i0 or pj[i0:i1].mean() < pmin:
                continue
            w = fj[i0:i1]
            kk = int(np.argmax(w))
            if w[kk] <= 0 or kk in (0, len(w) - 1):   # sin pico interior
                continue
            desv[k, j] = (_parabola(fj, i0 + kk) * bin_m + s0 + bin_m / 2) - c

    # rellenar huecos y suavizar
    med = cfg["suavizado_segmentos"]
    for k in range(len(centros)):
        d = desv[k]
        ok = np.isfinite(d)
        if not ok.any():
            desv[k] = 0.0
            continue
        d = np.interp(t_seg, t_seg[ok], d[ok])
        if med > 1 and len(d) >= med:
            d = median_filter(d, size=med, mode="nearest")
        desv[k] = d

    info = dict(fwhm_m=fwhm, n_picos=len(centros), n_segmentos=nseg)
    return Hileras(az, dist, ancho, (x0, y0), centros, t_seg, desv, (tmin, tmax), info)
