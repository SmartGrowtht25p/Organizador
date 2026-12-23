"""Pipeline de nogal: conteo de árboles por hilera, faltas, tamaño de copa y NDVI por árbol.

Pasos (detalle en metodos/nogal_conteo_volumen.md):
1. DTM desde el DSM (suelo desnudo interpolado) → CHM = DSM − DTM (altura sobre el suelo).
2. Copa = CHM > altura mínima y NDVI > mínimo.
3. Por cuartel: hileras (la dirección que más árboles alinea), distancia entre plantas y posiciones del
   marco (hilera × distancia). Alrededor de cada posición hay una zona de búsqueda.
4. Dentro de cada zona se ubica el centro del árbol (pico de altura). Sin pico, la altura y el NDVI
   deciden: árbol, árbol chico o falta. Los árboles corridos del marco se cuentan igual (fuera_marco).
5. Copa de cada árbol (watershed del CHM) → área, altura, volumen aparente y NDVI medio.
6. Clases de tamaño (chica / mediana / grande) y de vigor (NDVI), replantes.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

from .segmentacion.arboles import copas as delinear_copas
from .segmentacion.arboles import dtm_desde_dsm, picos, suavizar
from .segmentacion.hileras import _st, st_a_xy
from .segmentacion.marco import centro_hilera as _centro_hilera
from .segmentacion.marco import DistanciaLocal, hileras_por_arboles, moda_distancia, posiciones_marco
from .zonal.cuarteles import rasterizar, resumen_ndvi

NOMBRES_TAMANO = ["chica", "mediana", "grande"]
NOMBRES_VIGOR = ["bajo", "medio", "alto"]


@dataclass
class ResultadoNogal:
    dtm: np.ndarray
    chm: np.ndarray                    # float32, altura sobre el suelo (m)
    copa: np.ndarray                   # bool, píxel de copa
    copas: np.ndarray                  # int32, id de árbol por píxel (0 = sin copa asignada)
    lab_cuartel: np.ndarray
    arboles: gpd.GeoDataFrame          # puntos, un registro por árbol
    faltas: gpd.GeoDataFrame           # puntos, posiciones del marco sin árbol
    hileras: gpd.GeoDataFrame          # líneas centrales
    tabla: list = field(default_factory=list)
    cortes_tamano: list = field(default_factory=list)
    cortes_vigor: list = field(default_factory=list)
    info: dict = field(default_factory=dict)


# ----------------------------------------------------------------- utilidades
def _xy(r, c, t):
    return t.c + (c + 0.5) * t.a, t.f + (r + 0.5) * t.e


def _rc(x, y, t):
    return ((y - t.f) / t.e - 0.5), ((x - t.c) / t.a - 0.5)


def _fusionar(xp, yp, h, sep, sep_valle, valle_frac, chm_s, t_aff):
    """Picos de una hilera → un pico por árbol. Greedy por altura: queda el más alto y se descartan los
    que estén a menos de `sep` (por pico), salvo que estén a más de `sep_valle` y entre los dos la copa baje a menos
    de `valle_frac` × el más bajo (dos copas separadas: árboles plantados más juntos que el marco)."""
    orden = np.argsort(-h)
    acep = []
    for i in orden:
        sirve = True
        for j in acep:
            d = float(np.hypot(xp[i] - xp[j], yp[i] - yp[j]))
            if d >= min(sep[i], sep[j]):
                continue
            if d >= sep_valle:
                u = np.linspace(0, 1, 15)
                r, c = _rc(xp[i] + u * (xp[j] - xp[i]), yp[i] + u * (yp[j] - yp[i]), t_aff)
                if chm_s[np.round(r).astype(int), np.round(c).astype(int)].min() < valle_frac * h[i]:
                    continue
            sirve = False
            break
        if sirve:
            acep.append(i)
    return np.array(acep, dtype=int)


def clases(v: np.ndarray, metodo: str, cortes_rel=None, cortes_fijos=None, n=3):
    ok = np.isfinite(v)
    if metodo == "fijo":
        cortes = [float(x) for x in cortes_fijos]
    elif metodo == "relativo":
        med = float(np.median(v[ok]))
        cortes = [float(r * med) for r in cortes_rel]
    else:
        cortes = [float(c) for c in np.quantile(v[ok], np.arange(1, n) / n)]
    cl = np.zeros(v.shape, "uint8")
    cl[ok] = (np.digitize(v[ok], cortes) + 1).astype("uint8")
    return cl, cortes


def _ventana(x, y, radio_m, chm_s, sel, t_aff):
    """Disco de `radio_m` alrededor de (x, y): (r0, c0, rad, disco, ventana); None si cae fuera o sin dato."""
    rad = max(1, int(round(radio_m / abs(t_aff.a))))
    r0, c0 = (int(round(float(v_))) for v_ in _rc(x, y, t_aff))
    if not (rad <= r0 < chm_s.shape[0] - rad and rad <= c0 < chm_s.shape[1] - rad):
        return None
    yy, xx = np.mgrid[-rad:rad + 1, -rad:rad + 1]
    disco = xx ** 2 + yy ** 2 <= rad ** 2
    w = (slice(r0 - rad, r0 + rad + 1), slice(c0 - rad, c0 + rad + 1))
    if sel[w][disco].mean() < 0.5:
        return None
    return r0, c0, rad, disco, w


def _subir(h, r, c):
    """Desde (r, c) sube por la pendiente hasta el máximo local de `h`."""
    while True:
        r0, c0 = max(r - 1, 0), max(c - 1, 0)
        w = h[r0:r + 2, c0:c + 2]
        i, j = np.unravel_index(int(np.argmax(w)), w.shape)
        if w[i, j] <= h[r, c]:
            return r, c
        r, c = r0 + int(i), c0 + int(j)


def _clasificar_zona(x, y, chm_s, ndvi_s, sel, t_aff, r_zona, cfg_a):
    """Zona de búsqueda de una posición del marco donde no hubo un pico claro: ¿árbol, chico o falta?

    Devuelve (tipo, x, y, altura):
      "arbol" → copa >= arboles.altura_min_m CENTRADA en la zona (no el borde de la copa vecina);
      "chico" → altura >= chico_altura_min_m y NDVI (p75) >= chico_ndvi_min cerca del centro;
      "falta" → menos de falta_altura_max_m, o vegetación baja sin NDVI de planta;
      None    → sin dato o fuera del cuartel."""
    v = _ventana(x, y, r_zona, chm_s, sel, t_aff)
    if v is None:
        return None
    r0, c0, rad, disco, w = v
    disco_zona, w_zona = disco, w
    h = np.where(disco, chm_s[w], -1.0)
    i, j = np.unravel_index(int(np.argmax(h)), h.shape)
    if h[i, j] >= cfg_a["altura_min_m"] and np.hypot(i - rad, j - rad) < 0.8 * rad:
        xa, ya = _xy(r0 - rad + i, c0 - rad + j, t_aff)
        return "arbol", float(xa), float(ya), float(h[i, j])
    v = _ventana(x, y, cfg_a["chico_radio_m"], chm_s, sel, t_aff)
    if v is None:
        return None
    r0, c0, rad, disco, w = v
    h = np.where(disco, chm_s[w], -1.0)
    i, j = np.unravel_index(int(np.argmax(h)), h.shape)
    hmax = float(h[i, j])
    nv = ndvi_s[w][disco] if ndvi_s is not None else np.array([])
    nv = nv[np.isfinite(nv)]
    verde = nv.size > 0 and float(np.percentile(nv, 75)) >= cfg_a["chico_ndvi_min"]
    # tiene que sobresalir de lo que la rodea: un manchón parejo de maleza no es un replante
    fondo = float(np.percentile(chm_s[w_zona][disco_zona], 25))
    if hmax - fondo >= cfg_a["chico_altura_min_m"] and verde:
        # y tener su propio pico: se sube por la copa hasta el punto más alto. Si sale de la zona de
        # búsqueda era la ladera de la copa vecina (en copas cerradas, el valle entre dos árboles)
        r1, c1 = _subir(chm_s, r0 - rad + i, c0 - rad + j)
        rz, cz = (float(v_) for v_ in _rc(x, y, t_aff))
        if np.hypot(r1 - rz, c1 - cz) * abs(t_aff.a) > r_zona:
            return None
        xa, ya = _xy(r1, c1, t_aff)
        hmax = float(chm_s[r1, c1])
        return "chico", float(xa), float(ya), hmax
    return "falta", float(x), float(y), hmax


# ------------------------------------------------------------------ cuartel
TIPOS_CORRECCION = ("quitar_arbol", "quitar_falta", "agregar_arbol", "agregar_falta")


def aplicar_correcciones(corr, arboles, faltas, hil, k2nh, chm_s, t_aff, c, dist_p, cfg_a, log=print):
    """Aplica las correcciones manuales (puntos de QGIS) a las listas de árboles y faltas del cuartel.

    Orden: primero se quita, después se agrega. "Quitar" borra el árbol/falta más cercano dentro del
    radio; "agregar árbol" además borra una falta automática que esté en ese lugar.
    Devuelve el conteo de cada tipo aplicado y de las que no encontraron nada para quitar.
    """
    st = dict(arboles_agregados=0, arboles_quitados=0, faltas_agregadas=0, faltas_quitadas=0,
              correcciones_sin_efecto=0, correcciones_ya_detectadas=0)
    if corr is None or not len(corr):
        return st
    rad2 = min(cfg_a["radio_correccion_m"], 0.5 * dist_p) ** 2
    x0, y0 = hil.origen

    def cercano(lista, x, y):
        if not lista:
            return None
        d = [(e["x"] - x) ** 2 + (e["y"] - y) ** 2 for e in lista]
        i = int(np.argmin(d))
        return i if d[i] <= rad2 else None

    def hilera(x, y):
        s, t = _st(np.array([x - x0]), np.array([y - y0]), hil.azimut)
        if not len(hil.centros_s):
            return 0
        k = int(np.argmin([abs(_centro_hilera(hil, kk, t)[0] - s[0]) for kk in range(len(hil.centros_s))]))
        return k2nh.get(k, 0)

    for tipo in TIPOS_CORRECCION:
        for x, y in corr.loc[corr["tipo"] == tipo, ["x", "y"]].itertuples(index=False):
            if tipo in ("quitar_arbol", "quitar_falta"):
                lista = arboles if tipo == "quitar_arbol" else faltas
                i = cercano(lista, x, y)
                if i is None:
                    st["correcciones_sin_efecto"] += 1
                    log(f"Cuartel {c}: '{tipo}' en E {x:.1f} N {y:.1f} no tiene nada a menos de "
                        f"{rad2 ** 0.5:.1f} m; se ignora.")
                    continue
                lista.pop(i)
                st["arboles_quitados" if tipo == "quitar_arbol" else "faltas_quitadas"] += 1
            elif tipo == "agregar_arbol":
                if cercano(arboles, x, y) is not None:   # el proceso ya lo cuenta (p. ej. por marco)
                    st["correcciones_ya_detectadas"] += 1
                    i = cercano(faltas, x, y)
                    if i is not None:
                        faltas.pop(i)
                    continue
                r, cc = (int(round(v_)) for v_ in _rc(x, y, t_aff))
                r = min(max(r, 0), chm_s.shape[0] - 1)
                cc = min(max(cc, 0), chm_s.shape[1] - 1)
                i = cercano(faltas, x, y)
                if i is not None:
                    faltas.pop(i)
                    st["faltas_quitadas"] += 1
                arboles.append(dict(cuartel=c, hilera=hilera(x, y), x=float(x), y=float(y), r=r, c=cc,
                                    altura_pico_m=float(chm_s[r, cc]), origen="manual"))
                st["arboles_agregados"] += 1
            else:
                if cercano(faltas, x, y) is not None:
                    st["correcciones_ya_detectadas"] += 1
                    continue
                faltas.append(dict(cuartel=c, hilera=hilera(x, y), x=float(x), y=float(y),
                                   altura_max_m=np.nan, origen="manual"))
                st["faltas_agregadas"] += 1
    return st


def procesar_cuartel(c, poligono, sel, copa, chm_s, grilla, cfg, corr=None, ndvi_s=None, log=print):
    """Hileras, árboles y faltas de un cuartel. `sel`, `copa`, `chm_s` ya recortados a su ventana.

    `corr`: correcciones manuales del cuartel (columnas x, y, tipo), se aplican al final."""
    cfg_h, cfg_a = cfg["hileras"], cfg["arboles"]
    t_aff, px = grilla.transform, grilla.px
    rr, cc = np.nonzero(sel)
    xa, ya = _xy(rr, cc, t_aff)
    v = copa[rr, cc]
    pk = picos(chm_s, copa & sel, int(round(cfg_a["sep_min_m"] / px)), cfg_a["altura_min_m"])
    xp, yp = _xy(pk[:, 0], pk[:, 1], t_aff)
    hil = hileras_por_arboles(xa[v], ya[v], xa, ya, xp, yp, cfg_h, px, int(cfg_a["orientaciones_a_probar"]),
                              cfg_a["alineacion_tol_frac"])
    x0, y0 = hil.origen
    dist_h = hil.distancia_m

    # asignación de picos a hilera
    hp = chm_s[pk[:, 0], pk[:, 1]]
    s, t = _st(xp - x0, yp - y0, hil.azimut)
    S = np.stack([_centro_hilera(hil, k, t) for k in range(len(hil.centros_s))]) if len(hil.centros_s) else None
    if S is None or not len(pk):
        return hil, [], [], [], dict(distancia_plantas_m=np.nan, picos=len(pk), n_arboles_auto=0, n_faltas_auto=0,
                                     arboles_agregados=0, arboles_quitados=0, faltas_agregadas=0,
                                     faltas_quitadas=0, correcciones_sin_efecto=0,
                                     correcciones_ya_detectadas=0, arboles_por_marco=0, chicos_por_marco=0,
                                     fuera_de_marco=0)
    ds = np.abs(S - s[None])
    kh = np.argmin(ds, axis=0)
    en_hil = ds[kh, np.arange(len(kh))] <= cfg_a["dist_max_hilera_frac"] * dist_h
    fuera = int((~en_hil).sum())

    # distancia entre plantas: la del cuartel y la de cada zona (puede haber más de un marco)
    d_cfg = cfg_a.get("distancia_plantas_m", "auto")
    if d_cfg in (None, "auto"):
        pares = []
        for k in np.unique(kh[en_hil]):
            i = np.flatnonzero(en_hil & (kh == k))
            i = i[np.argsort(t[i])]
            pares += list(zip((s[i][1:] + s[i][:-1]) / 2, (t[i][1:] + t[i][:-1]) / 2, np.diff(t[i])))
        rango = cfg_a["rango_distancia_plantas_m"]
        dist_p = moda_distancia(np.array([p[2] for p in pares]), rango)
        if not np.isfinite(dist_p):
            raise RuntimeError("No hay pares de árboles vecinos para medir la distancia entre plantas; "
                               "fijar `arboles.distancia_plantas_m` en la config.")
        dist_local = DistanciaLocal(pares, rango, dist_p, cfg_a["marco_ventana_m"], cfg_a["marco_min_pares"])
    else:
        dist_p = float(d_cfg)

        def dist_local(_s, tg):
            return np.full(len(tg), dist_p)

    # posiciones del marco (hilera × distancia entre plantas) y árbol dentro de la zona de cada una
    lineas = hil.lineas_xy()
    arboles, faltas, filas_hil = [], [], []
    k2nh = {}
    n_h = 0
    paso = cfg_a["marco_paso_m"]
    interior = poligono.buffer(-cfg_a["borde_m"])
    n_marco = dict(arbol=0, chico=0, fuera=0)
    cand_f, cadenas, distancias = [], [], []
    for k in range(len(hil.centros_s)):
        geom = LineString(lineas[k]).intersection(poligono)
        idx = np.flatnonzero(en_hil & (kh == k))
        if geom.is_empty or (geom.length < cfg_h["largo_min_hilera_m"] and idx.size == 0):
            continue
        n_h += 1
        k2nh[k] = n_h
        t_h = np.arange(hil.t_rango[0], hil.t_rango[1] + 5, 5.0)
        dp_h = dist_local(hil.centros_s[k], t_h)
        dp_med = float(np.median(np.interp(t[idx], t_h, dp_h))) if idx.size else dist_p
        acep = idx[_fusionar(xp[idx], yp[idx], hp[idx], cfg_a["sep_min_frac"] * np.interp(t[idx], t_h, dp_h),
                             cfg_a["sep_valle_frac"] * dp_med,
                             cfg_a["valle_frac"], chm_s, t_aff)] if idx.size else idx
        distancias += list(np.interp(t[acep], t_h, dp_h))
        usados = set()
        propios = []
        for parte in getattr(geom, "geoms", [geom]):
            if parte.geom_type != "LineString" or parte.length < dist_p:
                continue
            xy = np.array(parte.coords)
            tt = _st(xy[:, 0] - x0, xy[:, 1] - y0, hil.azimut)[1]
            tg = np.arange(tt.min(), tt.max() + paso / 2, paso)
            sg = _centro_hilera(hil, k, tg)
            xg, yg = st_a_xy(sg, tg, hil.azimut)
            # evidencia: cercanía a un pico de altura (centro de copa) + altura de copa en la línea
            ev = np.zeros(len(tg))
            dpl = np.interp(tg, t_h, dp_h)
            for i in acep:
                ev = np.maximum(ev, np.exp(-0.5 * ((tg - t[i]) / (cfg_a["marco_sigma_frac"] * dpl)) ** 2))
            rg, cg = _rc(xg + x0, yg + y0, t_aff)
            hl = chm_s[np.clip(np.round(rg).astype(int), 0, chm_s.shape[0] - 1),
                       np.clip(np.round(cg).astype(int), 0, chm_s.shape[1] - 1)]
            ev = 0.8 * ev + 0.2 * np.clip(hl / cfg_a["altura_min_m"], 0, 1)
            pos = posiciones_marco(ev, paso, dpl, cfg_a["marco_tolerancia"], cfg_a["marco_rigidez"])
            # pares (posición, pico) de menor a mayor distancia, uno a uno, dentro de la zona
            pares = sorted((abs(tg[q] - t[i]), int(q), int(i)) for q in pos for i in acep
                           if abs(tg[q] - t[i]) <= cfg_a["zona_radio_frac"] * dpl[q])
            con_arbol = set()
            for _, q, i in pares:
                if q in con_arbol or i in usados:
                    continue
                con_arbol.add(q)
                usados.add(i)
                propios.append((float(xp[i]), float(yp[i]), int(pk[i, 0]), int(pk[i, 1]), float(hp[i]), "auto"))
            corrida = len(cadenas)
            cadenas.append(len(pos))
            for o, q in enumerate(pos):
                if int(q) not in con_arbol:
                    cand_f.append((n_h, (corrida, o), float(dpl[q]), float(xg[q] + x0), float(yg[q] + y0)))
        # picos claros que no caen en ninguna zona: árbol corrido del marco (se cuenta y queda señalado)
        for i in acep:
            if i not in usados:
                propios.append((float(xp[i]), float(yp[i]), int(pk[i, 0]), int(pk[i, 1]), float(hp[i]),
                                "fuera_marco"))
                n_marco["fuera"] += 1
        # línea con muy pocos árboles claros = camino, cerco o borde, no una hilera plantada:
        # se dejan sus árboles, pero no se suman árboles chicos ni faltas
        n_pos = len(propios) + sum(1 for f_ in cand_f if f_[0] == n_h)
        if len(propios) < cfg_a["hilera_arboles_min_frac"] * n_pos:
            cand_f = [f_ for f_ in cand_f if f_[0] != n_h]
        for x_, y_, r_, c_, h_, o_ in propios:
            arboles.append(dict(cuartel=c, hilera=n_h, x=x_, y=y_, r=r_, c=c_, altura_pico_m=h_, origen=o_))
        filas_hil.append(dict(cuartel=c, hilera=n_h, largo_m=geom.length, geometry=geom))

    # posiciones sin pico: se clasifican con altura + NDVI, lejos de los árboles ya ubicados
    pts = [(a["x"], a["y"]) for a in arboles]
    arbol_xy = cKDTree(pts) if pts else None
    conf, nuevos = [], []
    for nh, k, dpq, xq, yq in cand_f:
        cerca = cfg_a["falta_sep_frac"] * min(dpq, dist_h)
        if arbol_xy is not None and arbol_xy.query((xq, yq))[0] < cerca:
            continue
        p = _clasificar_zona(xq, yq, chm_s, ndvi_s, sel, t_aff, cfg_a["zona_radio_frac"] * dpq, cfg_a)
        if p is None:
            continue
        tipo, xa_, ya_, ha_ = p
        if tipo == "falta":
            conf.append((nh, xa_, ya_, ha_, k))
            continue
        if (arbol_xy is not None and arbol_xy.query((xa_, ya_))[0] < cerca) \
                or any(np.hypot(xa_ - xn, ya_ - yn) < cerca for xn, yn in nuevos):
            continue    # es la copa del vecino, no otro árbol
        nuevos.append((xa_, ya_))
        r_, c_ = (int(round(float(v_))) for v_ in _rc(xa_, ya_, t_aff))
        arboles.append(dict(cuartel=c, hilera=nh, x=xa_, y=ya_, r=r_, c=c_, altura_pico_m=ha_,
                            origen="marco" if tipo == "arbol" else "marco_chico"))
        n_marco[tipo] += 1
    # falta = lugar plantado sin planta: tiene que haber árboles alrededor, y en su hilera a los dos lados
    # (si no, es camino, cabecera o zona sin plantar)
    if conf and arboles:
        arbol_xy = cKDTree([(a["x"], a["y"]) for a in arboles])
        vacias = {k for *_, k in conf}
        for nh, xf, yf, hmax, (cad, o) in conf:
            i0 = i1 = o
            while (cad, i0 - 1) in vacias:
                i0 -= 1
            while (cad, i1 + 1) in vacias:
                i1 += 1
            if i1 - i0 + 1 > cfg_a["faltas_seguidas_max"]:
                continue
            if not cfg_a["faltas_en_cabeceras"] and (i0 == 0 or i1 == cadenas[cad] - 1):
                continue
            vec = arbol_xy.query_ball_point((xf, yf), cfg_a["falta_vecinos_radio_frac"] * dist_h)
            if len(vec) >= cfg_a["falta_vecinos_min"] and interior.contains(Point(xf, yf)):
                faltas.append(dict(cuartel=c, hilera=nh, x=xf, y=yf, altura_max_m=hmax, origen="auto"))
    n_a_auto, n_f_auto = len(arboles), len(faltas)
    st = aplicar_correcciones(corr, arboles, faltas, hil, k2nh, chm_s, t_aff, c, dist_p, cfg_a, log=log)
    for fh in filas_hil:
        fh["n_arboles"] = sum(1 for a in arboles if a["hilera"] == fh["hilera"])
        fh["n_faltas"] = sum(1 for f in faltas if f["hilera"] == fh["hilera"])
    p10, p90 = (float(v_) for v_ in np.percentile(distancias or [dist_p], [10, 90]))
    if p90 - p10 > 0.15 * dist_p:
        log(f"Cuartel {c}: AVISO, más de un marco: la distancia entre plantas va de {p10:.1f} a {p90:.1f} m "
            f"según la zona. Se usa la de cada zona.")
    info = dict(distancia_plantas_m=dist_p, distancia_plantas_p10_m=p10, distancia_plantas_p90_m=p90, picos=int(len(pk)), picos_fuera_hilera=fuera,
                n_arboles_auto=n_a_auto, n_faltas_auto=n_f_auto,
                arboles_por_marco=n_marco["arbol"], chicos_por_marco=n_marco["chico"],
                fuera_de_marco=n_marco["fuera"], **st)
    msg = (f"Cuartel {c}: {n_h} hileras a {dist_h:.2f} m (azimut {hil.azimut:.1f}°), "
           f"plantas a {dist_p:.2f} m, {n_a_auto} árboles (de ellos {n_marco['arbol']} por marco y "
           f"{n_marco['chico']} chicos; {n_marco['fuera']} corridos del marco), {n_f_auto} faltas "
           f"({fuera} picos fuera de hilera descartados)")
    if any(st.values()):
        msg += (f" · correcciones: +{st['arboles_agregados']}/−{st['arboles_quitados']} árboles, "
                f"+{st['faltas_agregadas']}/−{st['faltas_quitadas']} faltas → {len(arboles)} árboles, "
                f"{len(faltas)} faltas")
    log(msg)
    return hil, arboles, faltas, filas_hil, info


# ---------------------------------------------------------------- pipeline
def procesar_nogal(ndvi: np.ndarray, dsm: np.ndarray, grilla, cuarteles: gpd.GeoDataFrame, cfg: dict,
                   correcciones: gpd.GeoDataFrame | None = None, log=print) -> ResultadoNogal:
    """`correcciones`: puntos con campo `tipo` (agregar_arbol, quitar_arbol, agregar_falta, quitar_falta)."""
    px = grilla.px
    corr = None
    if correcciones is not None and len(correcciones):
        corr = correcciones.to_crs(grilla.crs)
        corr = corr[corr.geometry.notna() & ~corr.geometry.is_empty].copy()
        corr["tipo"] = corr["tipo"].fillna("(sin tipo)").astype(str).str.strip().str.lower()
        malos = corr[~corr["tipo"].isin(TIPOS_CORRECCION)]
        if len(malos):
            log(f"AVISO correcciones: {len(malos)} puntos con tipo desconocido "
                f"({', '.join(sorted(set(malos['tipo'])))}); se ignoran.")
        corr = corr[corr["tipo"].isin(TIPOS_CORRECCION)]
        corr["x"], corr["y"] = corr.geometry.x, corr.geometry.y
        fuera = ~corr.geometry.within(cuarteles.union_all())
        if fuera.any():
            log(f"AVISO correcciones: {int(fuera.sum())} puntos fuera de los cuarteles del vuelo; se ignoran.")
        log(f"Correcciones manuales: {len(corr) - int(fuera.sum())} puntos "
            f"({', '.join(f'{k}: {int((corr.tipo == k).sum())}' for k in TIPOS_CORRECCION)})")
    cfg_c = cfg["copas"]
    log("Terreno (DTM) desde el DSM…")
    dtm = dtm_desde_dsm(dsm, ndvi, px, cfg["terreno"], log=log)
    chm = (dsm - dtm).astype("float32")
    chm[np.isfinite(chm) & (chm < 0)] = 0
    chm_s = suavizar(chm, cfg_c["suavizado_m"] / px)
    valido = np.isfinite(ndvi) & np.isfinite(chm)
    copa = valido & (chm > cfg_c["altura_min_m"]) & (ndvi > cfg_c["ndvi_min"])
    lab = rasterizar(cuarteles, grilla)

    arboles, faltas, hileras, info = [], [], [], {}
    copas_id = np.zeros(ndvi.shape, "int32")
    gid = 0
    for _, fila in cuarteles.iterrows():
        c = int(fila["cuartel"])
        sel_full = valido & (lab == c)
        if not sel_full.any():
            log(f"Cuartel {c}: sin datos en este vuelo, se omite.")
            continue
        rs, cs = np.nonzero(sel_full.any(axis=1))[0], np.nonzero(sel_full.any(axis=0))[0]
        sl = (slice(rs[0], rs[-1] + 1), slice(cs[0], cs[-1] + 1))
        sub = grilla.__class__(grilla.transform * grilla.transform.translation(cs[0], rs[0]),
                               grilla.crs, rs[-1] + 1 - rs[0], cs[-1] + 1 - cs[0])
        corr_c = corr[corr.geometry.within(fila.geometry)] if corr is not None else None
        hil, arb, fal, fh, inf = procesar_cuartel(c, fila.geometry, sel_full[sl], copa[sl], chm_s[sl],
                                                  sub, cfg, corr=corr_c, ndvi_s=ndvi[sl], log=log)
        inf.update(distancia_hileras_m=hil.distancia_m, azimut=hil.azimut)
        info[c] = inf
        if not arb:
            continue
        ids = np.arange(gid + 1, gid + 1 + len(arb))
        gid += len(arb)
        rc = np.array([[a["r"], a["c"]] for a in arb])
        cop = delinear_copas(chm_s[sl], copa[sl] & sel_full[sl], rc, ids)
        copas_id[sl] = np.where(cop > 0, cop, copas_id[sl])
        for a, i in zip(arb, ids):
            a["id"] = int(i)
            a["r"] += int(rs[0])
            a["c"] += int(cs[0])
        arboles += arb
        faltas += fal
        hileras += fh

    # atributos por árbol (bincount sobre el ráster de copas)
    n = gid + 1
    idv = copas_id.ravel()
    m = idv > 0
    npx = np.bincount(idv[m], minlength=n)
    s_chm = np.bincount(idv[m], weights=chm.ravel()[m], minlength=n)
    s_ndvi = np.bincount(idv[m], weights=ndvi.ravel()[m], minlength=n)
    alt = ndi.maximum(chm_s, copas_id, np.arange(n)) if n > 1 else np.zeros(n)
    for a in arboles:
        i = a["id"]
        a["area_copa_m2"] = float(npx[i] * px * px)
        a["diametro_copa_m"] = float(2 * np.sqrt(npx[i] * px * px / np.pi))
        a["volumen_m3"] = float(s_chm[i] * px * px)
        if npx[i]:
            a["altura_m"] = float(alt[i])
            a["ndvi_medio"] = float(s_ndvi[i] / npx[i])
        else:   # árbol agregado a mano sin copa detectable (replante chico): valores del punto
            a["altura_m"] = a["altura_pico_m"]
            v = ndvi[a["r"], a["c"]]
            a["ndvi_medio"] = float(v) if np.isfinite(v) else float(np.nanmedian(ndvi[copa]))

    cfg_t, cfg_v = cfg["tamano"], cfg["clases_vigor"]
    var = np.array([a[cfg_t["variable"]] for a in arboles], dtype=float)
    cl_t, cortes_t = clases(var, cfg_t["metodo"], cfg_t.get("cortes_rel"), cfg_t.get("cortes_fijos"))
    nd = np.array([a["ndvi_medio"] for a in arboles], dtype=float)
    cl_v, cortes_v = clases(nd, cfg_v["metodo"], None, cfg_v.get("cortes_fijos"), cfg_v["n_clases"])
    med_cu = {}
    for a in arboles:
        med_cu.setdefault(a["cuartel"], []).append(a[cfg_t["variable"]])
    med_cu = {k: float(np.median(v)) for k, v in med_cu.items()}
    for a, kt, kv in zip(arboles, cl_t, cl_v):
        a["tamano"] = NOMBRES_TAMANO[kt - 1] if kt else ""
        a["clase_tamano"] = int(kt)
        a["vigor"] = NOMBRES_VIGOR[kv - 1] if kv and cfg_v["n_clases"] == 3 else str(kv)
        a["clase_vigor"] = int(kv)
        a["replante"] = bool(a[cfg_t["variable"]] < cfg_t["replante_umbral_rel"] * med_cu[a["cuartel"]])

    crs = grilla.crs
    g_arb = gpd.GeoDataFrame(arboles, geometry=gpd.points_from_xy([a["x"] for a in arboles],
                                                                  [a["y"] for a in arboles]), crs=crs)
    g_fal = gpd.GeoDataFrame(faltas, geometry=gpd.points_from_xy([f["x"] for f in faltas],
                                                                 [f["y"] for f in faltas]), crs=crs) \
        if faltas else gpd.GeoDataFrame(columns=["cuartel", "hilera", "x", "y", "geometry"], geometry="geometry", crs=crs)
    if faltas:
        g_fal["id"] = np.arange(1, len(faltas) + 1)
    g_hil = gpd.GeoDataFrame(hileras, geometry="geometry", crs=crs)
    g_hil["id"] = np.arange(1, len(g_hil) + 1)
    # NDVI medio por hilera (promedio de sus árboles)
    nd_h = g_arb.groupby(["cuartel", "hilera"])["ndvi_medio"].mean()
    g_hil["ndvi_medio"] = [nd_h.get((r.cuartel, r.hilera), np.nan) for r in g_hil.itertuples()]

    tabla = tabla_cuarteles(cuarteles, g_arb, g_fal, g_hil, info, lab, valido, copa, ndvi, px)
    return ResultadoNogal(dtm, chm, copa, copas_id, lab, g_arb, g_fal, g_hil, tabla, cortes_t, cortes_v,
                          info)


def tabla_cuarteles(cuarteles, arb, fal, hil, info, lab, valido, copa, ndvi, px):
    tabla = []
    for _, fila in cuarteles.iterrows():
        c = int(fila["cuartel"])
        if c not in info:
            continue
        a = arb[arb["cuartel"] == c]
        n_a, n_f = len(a), int((fal["cuartel"] == c).sum()) if len(fal) else 0
        m = lab == c
        n_val = int((m & valido).sum())
        sup = fila.geometry.area / 1e4
        r = dict(cuartel=c, superficie_ha=sup, superficie_con_dato_ha=n_val * px * px / 1e4,
                 n_hileras=int((hil["cuartel"] == c).sum()),
                 distancia_hileras_m=info[c]["distancia_hileras_m"],
                 distancia_plantas_m=info[c]["distancia_plantas_m"],
                 orientacion_azimut_deg=info[c]["azimut"],
                 n_arboles=n_a, arboles_ha=n_a / sup, n_faltas=n_f,
                 faltas_pct=100 * n_f / max(n_a + n_f, 1),
                 n_chica=int((a["tamano"] == "chica").sum()), n_mediana=int((a["tamano"] == "mediana").sum()),
                 n_grande=int((a["tamano"] == "grande").sum()), n_replantes=int(a["replante"].sum()),
                 cobertura_copa_pct=100 * int((m & copa).sum()) / max(n_val, 1),
                 area_copa_media_m2=float(a["area_copa_m2"].mean()) if n_a else np.nan,
                 altura_media_m=float(a["altura_m"].mean()) if n_a else np.nan,
                 volumen_medio_m3=float(a["volumen_m3"].mean()) if n_a else np.nan)
        # correcciones manuales = error medido del conteo automático (solo en lo que se revisó)
        i = info[c]
        r.update(n_arboles_auto=i["n_arboles_auto"], arboles_agregados=i["arboles_agregados"],
                 arboles_quitados=i["arboles_quitados"], n_faltas_auto=i["n_faltas_auto"],
                 faltas_agregadas=i["faltas_agregadas"], faltas_quitadas=i["faltas_quitadas"],
                 error_conteo_pct=100 * (i["arboles_agregados"] + i["arboles_quitados"]) / max(n_a, 1))
        r.update(resumen_ndvi(a["ndvi_medio"].to_numpy(dtype=float), "ndvi_arbol"))
        r.update(resumen_ndvi(ndvi[m & copa], "ndvi_copa_px"))
        r.update(resumen_ndvi(ndvi[m & valido], "ndvi_sin_filtrar"))
        tabla.append(r)
    return tabla
