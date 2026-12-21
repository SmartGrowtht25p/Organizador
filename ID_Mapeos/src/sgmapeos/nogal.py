"""Pipeline de nogal: conteo de árboles por hilera, faltas, tamaño de copa y NDVI por árbol.

Pasos (detalle en metodos/nogal_conteo_volumen.md):
1. DTM desde el DSM (suelo desnudo interpolado) → CHM = DSM − DTM (altura sobre el suelo).
2. Copa = CHM > altura mínima y NDVI > mínimo.
3. Por cuartel: hileras (mismo detector que vid), picos del CHM asignados a la hilera más cercana,
   distancia entre plantas (moda de la separación entre picos vecinos), fusión de picos dobles.
4. Faltas: huecos de la hilera mayores a 1,5 × la distancia entre plantas, confirmados sin copa.
5. Copa de cada árbol (watershed del CHM) → área, altura, volumen aparente y NDVI medio.
6. Clases de tamaño (chica / mediana / grande) y de vigor (NDVI), replantes.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import LineString, Point

from .segmentacion.arboles import copas as delinear_copas
from .segmentacion.arboles import dtm_desde_dsm, picos, suavizar
from .segmentacion.hileras import _st, detectar_hileras, st_a_xy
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


def _centro_hilera(hil, k, t):
    """Coordenada s del centro de la hilera k a lo largo de t (con el corrimiento por tramos)."""
    te = np.concatenate([[hil.t_rango[0]], hil.t_seg, [hil.t_rango[1]]])
    d = hil.desvio[k]
    de = np.concatenate([[d[0]], d, [d[-1]]])
    return hil.centros_s[k] + np.interp(t, te, de)


def distancia_plantas(dts: np.ndarray, rango, bin_m=0.1) -> float:
    """Moda (suavizada) de la separación entre picos vecinos de la misma hilera."""
    d = dts[(dts >= rango[0]) & (dts <= rango[1])]
    if d.size < 20:
        if d.size == 0:
            raise RuntimeError("No hay pares de árboles vecinos para medir la distancia entre plantas; "
                               "fijar `arboles.distancia_plantas_m` en la config.")
        return float(np.median(d))
    bordes = np.arange(rango[0], rango[1] + bin_m, bin_m)
    h = ndi.gaussian_filter1d(np.histogram(d, bordes)[0].astype(float), 3)
    k = int(np.argmax(h))
    return float((bordes[k] + bordes[k + 1]) / 2)


def _fusionar(t, h, sep):
    """Greedy por altura: se queda con el pico más alto y descarta los que estén a < sep."""
    orden = np.argsort(-h)
    acep = []
    for i in orden:
        if all(abs(t[i] - t[j]) >= sep for j in acep):
            acep.append(i)
    return np.array(sorted(acep, key=lambda i: t[i]), dtype=int)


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


def _max_disco(chm_s, sel, x, y, t_aff, disco, rad_px):
    """Máximo del CHM en un disco alrededor de (x, y) y fracción con dato; None si cae fuera."""
    r0, c0 = (int(round(v_)) for v_ in _rc(x, y, t_aff))
    if not (rad_px <= r0 < chm_s.shape[0] - rad_px and rad_px <= c0 < chm_s.shape[1] - rad_px):
        return None
    w = (slice(r0 - rad_px, r0 + rad_px + 1), slice(c0 - rad_px, c0 + rad_px + 1))
    return float(chm_s[w][disco].max()), float(sel[w][disco].mean())


def _clasificar_posicion(hil, k, tf, chm_s, ndvi_s, sel, t_aff, interior, disco, rad_px, cfg_a):
    """Posición del marco dentro de un hueco de la hilera: combina las tres evidencias
    (marco de plantación + altura + NDVI) y nunca la deja vacía.

    Devuelve (tipo, x, y, altura) con tipo:
      "arbol"  → copa >= arboles.altura_min_m en el disco (árbol que el pico no separó del vecino);
      "chico"  → altura >= arboles.chico_altura_min_m y NDVI (p75 del disco) >= arboles.chico_ndvi_min
                 (replante o árbol chico: planta viva baja);
      "falta"  → nada de lo anterior y las DOS hileras vecinas tienen árbol a esa altura;
      None     → fuera del cuartel, sin dato, o falta no confirmada (borde, camino, zona sin plantar).
    Consecuencia: en la primera y la última hilera del cuartel no se marcan faltas (sí árboles)."""
    x0, y0 = hil.origen
    sf = _centro_hilera(hil, k, np.array([tf]))[0]
    xf, yf = st_a_xy(sf, tf, hil.azimut)
    xf, yf = xf + x0, yf + y0
    if not interior.contains(Point(xf, yf)):
        return None
    r0, c0 = (int(round(v_)) for v_ in _rc(xf, yf, t_aff))
    if not (rad_px <= r0 < chm_s.shape[0] - rad_px and rad_px <= c0 < chm_s.shape[1] - rad_px):
        return None
    w = (slice(r0 - rad_px, r0 + rad_px + 1), slice(c0 - rad_px, c0 + rad_px + 1))
    if sel[w][disco].mean() < 0.8:
        return None
    h = np.where(disco, np.nan_to_num(chm_s[w], nan=0.0), -1.0)
    i, j = np.unravel_index(int(np.argmax(h)), h.shape)
    hmax = float(h[i, j])
    xa, ya = _xy(np.array([r0 - rad_px + i]), np.array([c0 - rad_px + j]), t_aff)
    if hmax >= cfg_a["altura_min_m"]:
        return "arbol", float(xa[0]), float(ya[0]), hmax
    # planta chica: se mira un disco más chico, centrado en el marco, para no tomar el borde de la copa vecina
    rp = max(1, int(round(cfg_a.get("chico_radio_m", 0.7) / abs(t_aff.a))))
    rp = min(rp, rad_px)
    wc = (slice(r0 - rp, r0 + rp + 1), slice(c0 - rp, c0 + rp + 1))
    yy, xx = np.mgrid[-rp:rp + 1, -rp:rp + 1]
    dc = xx ** 2 + yy ** 2 <= rp ** 2
    hc = np.where(dc, np.nan_to_num(chm_s[wc], nan=0.0), -1.0)
    ic, jc = np.unravel_index(int(np.argmax(hc)), hc.shape)
    hchico = float(hc[ic, jc])
    if ndvi_s is not None:
        nv = ndvi_s[wc][dc]
        nv = nv[np.isfinite(nv)]
        n75 = float(np.percentile(nv, 75)) if nv.size else np.nan
        if hchico >= cfg_a.get("chico_altura_min_m", 0.3) and n75 >= cfg_a.get("chico_ndvi_min", 0.2):
            xc, yc = _xy(np.array([r0 - rp + ic]), np.array([c0 - rp + jc]), t_aff)
            return "chico", float(xc[0]), float(yc[0]), hchico
    if hchico >= cfg_a.get("falta_altura_max_m", 0.3):
        return None     # algo hay (maleza, planta muy débil): no se afirma árbol ni falta
    for kv in (k - 1, k + 1):
        if not 0 <= kv < len(hil.centros_s):
            return None
        sv = _centro_hilera(hil, kv, np.array([tf]))[0]
        xv, yv = st_a_xy(sv, tf, hil.azimut)
        mv = _max_disco(chm_s, sel, xv + x0, yv + y0, t_aff, disco, rad_px)
        if mv is None or mv[0] < cfg_a["altura_min_m"]:
            return None
    return "falta", float(xf), float(yf), hmax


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
    hil = detectar_hileras(xa[v], ya[v], xa, ya, cfg_h, px)
    x0, y0 = hil.origen
    dist_h = hil.distancia_m

    # picos y asignación a hilera
    pk = picos(chm_s, copa & sel, int(round(cfg_a["sep_min_m"] / px)), cfg_a["altura_min_m"])
    xp, yp = _xy(pk[:, 0], pk[:, 1], t_aff)
    hp = chm_s[pk[:, 0], pk[:, 1]]
    s, t = _st(xp - x0, yp - y0, hil.azimut)
    S = np.stack([_centro_hilera(hil, k, t) for k in range(len(hil.centros_s))]) if len(hil.centros_s) else None
    if S is None or not len(pk):
        return hil, [], [], [], dict(distancia_plantas_m=np.nan, picos=len(pk), n_arboles_auto=0, n_faltas_auto=0,
                                     arboles_agregados=0, arboles_quitados=0, faltas_agregadas=0,
                                     faltas_quitadas=0, correcciones_sin_efecto=0,
                                     correcciones_ya_detectadas=0, arboles_por_marco=0, chicos_por_marco=0)
    ds = np.abs(S - s[None])
    kh = np.argmin(ds, axis=0)
    en_hil = ds[kh, np.arange(len(kh))] <= cfg_a["dist_max_hilera_frac"] * dist_h
    fuera = int((~en_hil).sum())

    # distancia entre plantas
    d_cfg = cfg_a.get("distancia_plantas_m", "auto")
    if d_cfg in (None, "auto"):
        dts = []
        for k in np.unique(kh[en_hil]):
            tk = np.sort(t[en_hil & (kh == k)])
            dts.append(np.diff(tk))
        dist_p = distancia_plantas(np.concatenate(dts) if dts else np.array([]),
                                   cfg_a["rango_distancia_plantas_m"])
    else:
        dist_p = float(d_cfg)
    sep = cfg_a["sep_min_frac"] * dist_p

    # líneas de hilera recortadas al cuartel
    lineas = hil.lineas_xy()
    arboles, faltas, filas_hil = [], [], []
    k2nh = {}
    n_h = 0
    r_falta = cfg_a["falta_radio_frac"] * dist_p
    rad_px = max(1, int(round(r_falta / px)))
    yy, xx = np.mgrid[-rad_px:rad_px + 1, -rad_px:rad_px + 1]
    disco = xx ** 2 + yy ** 2 <= rad_px ** 2
    interior = poligono.buffer(-0.5)
    n_marco = dict(arbol=0, chico=0)
    for k in range(len(hil.centros_s)):
        geom = LineString(lineas[k]).intersection(poligono)
        idx = np.flatnonzero(en_hil & (kh == k))
        if geom.is_empty or (geom.length < cfg_h["largo_min_hilera_m"] and idx.size == 0):
            continue
        n_h += 1
        k2nh[k] = n_h
        acep = idx[_fusionar(t[idx], hp[idx], sep)] if idx.size else idx
        ta = t[acep]
        for i in acep:
            arboles.append(dict(cuartel=c, hilera=n_h, x=float(xp[i]), y=float(yp[i]),
                                r=int(pk[i, 0]), c=int(pk[i, 1]), altura_pico_m=float(hp[i]), origen="auto"))
        # posiciones candidatas a falta
        cand = []
        for a_, b_ in zip(ta[:-1], ta[1:]):
            g = b_ - a_
            if g > cfg_a["falta_umbral_frac"] * dist_p:
                n = int(round(g / dist_p)) - 1
                cand += [a_ + j * g / (n + 1) for j in range(1, n + 1)]
        if cfg_a.get("faltas_en_cabeceras") and ta.size:
            partes = getattr(geom, "geoms", [geom])
            tt = np.concatenate([_st(np.array(p.coords)[:, 0] - x0, np.array(p.coords)[:, 1] - y0,
                                     hil.azimut)[1] for p in partes])
            for borde, primero, sgn in ((tt.min(), ta[0], 1), (tt.max(), ta[-1], -1)):
                hueco = abs(primero - borde) + dist_p / 2
                n = int(round(hueco / dist_p)) - 1
                cand += [primero - sgn * j * dist_p for j in range(1, n + 1)]
        conf = []
        for tf in cand:
            p = _clasificar_posicion(hil, k, tf, chm_s, ndvi_s, sel, t_aff, interior, disco, rad_px, cfg_a)
            if p is None:
                continue
            tipo, xq, yq, hq = p
            if tipo == "falta":
                conf.append((xq, yq, hq))
                continue
            r_, c_ = (int(round(v_)) for v_ in _rc(xq, yq, t_aff))
            arboles.append(dict(cuartel=c, hilera=n_h, x=xq, y=yq, r=r_, c=c_, altura_pico_m=hq,
                                origen="marco" if tipo == "arbol" else "marco_chico"))
            n_marco[tipo] += 1
        # una "hilera" con más huecos que árboles no es una hilera plantada (camino o borde del cuartel)
        n_arb_h = sum(1 for a in arboles if a["hilera"] == n_h)
        if conf and len(conf) > cfg_a["max_faltas_frac_hilera"] * (len(conf) + n_arb_h):
            conf = []
        for xf, yf, hmax in conf:
            faltas.append(dict(cuartel=c, hilera=n_h, x=xf, y=yf, altura_max_m=hmax, origen="auto"))
        filas_hil.append(dict(cuartel=c, hilera=n_h, largo_m=geom.length, geometry=geom))
    n_a_auto, n_f_auto = len(arboles), len(faltas)
    st = aplicar_correcciones(corr, arboles, faltas, hil, k2nh, chm_s, t_aff, c, dist_p, cfg_a, log=log)
    for fh in filas_hil:
        fh["n_arboles"] = sum(1 for a in arboles if a["hilera"] == fh["hilera"])
        fh["n_faltas"] = sum(1 for f in faltas if f["hilera"] == fh["hilera"])
    info = dict(distancia_plantas_m=dist_p, picos=int(len(pk)), picos_fuera_hilera=fuera,
                n_arboles_auto=n_a_auto, n_faltas_auto=n_f_auto,
                arboles_por_marco=n_marco["arbol"], chicos_por_marco=n_marco["chico"], **st)
    msg = (f"Cuartel {c}: {n_h} hileras a {dist_h:.2f} m (azimut {hil.azimut:.1f}°), "
           f"plantas a {dist_p:.2f} m, {n_a_auto} árboles (de ellos {n_marco['arbol']} por marco y "
           f"{n_marco['chico']} chicos), {n_f_auto} faltas "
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
