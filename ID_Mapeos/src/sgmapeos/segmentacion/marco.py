"""Marco de plantación: en qué punto de cada hilera tendría que haber un árbol.

La hilera da una línea; la distancia entre plantas da la otra. Donde se cruzan hay una posición del
marco. El marco real no es perfecto (replantes corridos, hileras que se abren), así que las posiciones
no salen de una regla rígida: se busca la cadena de puntos separados "más o menos" la distancia entre
plantas que mejor coincide con las copas (programación dinámica). En los huecos, donde no hay copa que
guíe, la cadena sigue sola a la distancia medida.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter1d

from .hileras import _st, detectar_hileras, orientaciones_candidatas


def posiciones_marco(evidencia: np.ndarray, paso_m: float, dist_p, tol: float, rigidez: float) -> np.ndarray:
    """Posiciones del marco a lo largo de una hilera (índices sobre `evidencia`).

    evidencia: 0–1 cada `paso_m` metros a lo largo de la hilera (1 = seguro hay árbol centrado ahí).
    dist_p: distancia entre plantas (m), un valor o uno por cada punto de `evidencia`.
    tol: cuánto puede variar cada separación (fracción de dist_p).
    rigidez: costo de apartarse de dist_p (más alto = marco más regular).
    """
    n = len(evidencia)
    if n < 2:
        return np.array([], dtype=int)
    dd = np.broadcast_to(np.asarray(dist_p, dtype=float) / paso_m, (n,))
    # se resta la evidencia media: agregar una posición de más no suma puntos por sí solo
    e = np.asarray(evidencia, dtype=float) - float(np.mean(evidencia))
    punt = np.empty(n)
    prev = np.full(n, -1)
    for i in range(n):
        d = dd[i]
        pmin = max(1, int(np.ceil(d * (1 - tol))))
        pasos = np.arange(pmin, max(pmin, int(np.floor(d * (1 + tol)))) + 1)
        pasos = pasos[pasos <= i]
        # la primera posición cae dentro de la primera distancia
        mejor, de = (0.0, -1) if i < d else (-np.inf, -1)
        if pasos.size:
            v = punt[i - pasos] - rigidez * ((pasos - d) / (tol * d)) ** 2
            k = int(np.argmax(v))
            if v[k] > mejor:
                mejor, de = v[k], int(i - pasos[k])
        punt[i] = mejor + e[i]
        prev[i] = de
    fin = max(0, int(n - dd[-1]))       # y la última, dentro de la última
    i = fin + int(np.argmax(punt[fin:]))
    out = []
    while i >= 0:
        out.append(i)
        i = prev[i]
    return np.array(out[::-1], dtype=int)


def moda_distancia(dts: np.ndarray, rango, bin_m: float = 0.1) -> float:
    """Moda (suavizada) de la separación entre árboles vecinos de la misma hilera; nan sin datos."""
    d = dts[(dts >= rango[0]) & (dts <= rango[1])]
    if d.size == 0:
        return np.nan
    if d.size < 20:
        return float(np.median(d))
    bordes = np.arange(rango[0], rango[1] + bin_m, bin_m)
    h = gaussian_filter1d(np.histogram(d, bordes)[0].astype(float), 3)
    k = int(np.argmax(h))
    return float((bordes[k] + bordes[k + 1]) / 2)


class DistanciaLocal:
    """Distancia entre plantas por zona del cuartel. Un cuartel puede tener más de un marco (dos
    plantaciones unidas, o intercaladas): se mide con los pares de árboles vecinos en una ventana."""

    def __init__(self, pares, rango, dist_global: float, ventana_m: float, min_pares: int):
        # pares: (s, t, separación) de cada par de árboles vecinos en su hilera
        self.pares = np.asarray(pares, dtype=float).reshape(-1, 3)
        self.rango, self.glob, self.v, self.min = rango, dist_global, ventana_m, min_pares

    def __call__(self, s0: float, tg: np.ndarray) -> np.ndarray:
        """Distancia entre plantas en cada punto `tg` de la hilera ubicada en `s0`."""
        nodos = np.arange(tg.min(), tg.max() + self.v / 2, self.v / 2)
        p = self.pares[np.abs(self.pares[:, 0] - s0) <= self.v / 2]
        val = []
        for t0 in nodos:
            d = p[np.abs(p[:, 1] - t0) <= self.v / 2, 2]
            val.append(moda_distancia(d, self.rango) if d.size >= self.min else self.glob)
        return np.interp(tg, nodos, val)


def centro_hilera(hil, k, t):
    """Coordenada s del centro de la hilera k a lo largo de t (con el corrimiento por tramos)."""
    te = np.concatenate([[hil.t_rango[0]], hil.t_seg, [hil.t_rango[1]]])
    d = hil.desvio[k]
    return hil.centros_s[k] + np.interp(t, te, np.concatenate([[d[0]], d, [d[-1]]]))


def alineacion(hil, xp, yp, tol_frac: float) -> float:
    """Fracción de árboles (picos) que caen sobre una hilera (± tol_frac × distancia entre hileras)."""
    if not len(hil.centros_s) or not len(xp):
        return 0.0
    s, t = _st(xp - hil.origen[0], yp - hil.origen[1], hil.azimut)
    d = np.min([np.abs(centro_hilera(hil, k, t) - s) for k in range(len(hil.centros_s))], axis=0)
    return float((d <= tol_frac * hil.distancia_m).mean())


def hileras_por_arboles(xv, yv, xa, ya, xp, yp, cfg: dict, px: float, n_cand: int, tol_frac: float):
    """Hileras de un marco de árboles. En un marco casi cuadrado hay varias direcciones que "parecen"
    hilera (también las diagonales): se prueban las más marcadas y queda la que más árboles alinea."""
    if cfg.get("orientacion", "auto") not in (None, "auto"):
        return detectar_hileras(xv, yv, xa, ya, cfg, px)
    mejor = None
    for az in orientaciones_candidatas(xv, yv, xa, ya, cfg, px, n_cand):
        try:
            h = detectar_hileras(xv, yv, xa, ya, {**cfg, "orientacion": float(az)}, px)
        except RuntimeError:            # sin periodicidad en esa dirección
            continue
        a = alineacion(h, xp, yp, tol_frac)
        if mejor is None or a > mejor[0]:
            mejor = (a, h)
    if mejor is None:
        return detectar_hileras(xv, yv, xa, ya, cfg, px)
    mejor[1].info["alineacion"] = mejor[0]
    return mejor[1]
