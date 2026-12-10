"""Nogal: mide el acierto del conteo automático contra las correcciones manuales (QGIS).

Corre la detección de árboles/faltas SIN correcciones sobre el CHM ya calculado
(03_analisis/chm.tif de la última corrida) y la compara con correcciones.gpkg:

- agregar_arbol  → acierto si ahora hay un árbol automático a < radio
- quitar_falta   → acierto si ya no hay falta automática a < radio
- agregar_falta  → acierto si ahora hay una falta automática a < radio
- quitar_arbol   → acierto si ya no hay árbol automático a < radio
Además cuenta los árboles/faltas NUEVOS (no estaban en la corrida anterior) que caen en zonas que el
usuario revisó y no corrigió: posibles errores nuevos a mirar.

Uso:
    python scripts/evaluar_nogal.py --ndvi D:\\Mapas\\Presidente\\NDVI.tif --vuelo <carpeta del vuelo> [--cuarteles 1 2]
       [--set arboles.chico_ndvi_min=0.45 ...]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sgmapeos.config import cargar_config  # noqa: E402
from sgmapeos.io.raster import leer_ndvi  # noqa: E402
from sgmapeos.nogal import procesar_cuartel  # noqa: E402
from sgmapeos.segmentacion.arboles import suavizar  # noqa: E402
from sgmapeos.zonal.cuarteles import rasterizar  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ndvi", required=True)
    ap.add_argument("--vuelo", required=True)
    ap.add_argument("--cuarteles", type=int, nargs="*", help="por defecto: los que tienen correcciones")
    ap.add_argument("--radio", type=float, default=2.0)
    ap.add_argument("--set", nargs="*", default=[], help="pisar parámetros: seccion.clave=valor")
    a = ap.parse_args(argv)

    vuelo = Path(a.vuelo).resolve()
    finca_dir = vuelo.parent.parent
    extras = [p for p in (finca_dir / "finca.yaml", vuelo / "proyecto.yaml") if p.exists()]
    cfg = cargar_config("nogal", *extras)
    for kv in a.set:
        k, v = kv.split("=")
        sec, clave = k.split(".")
        cfg[sec][clave] = float(v)

    an = vuelo / "03_analisis"
    with rasterio.open(an / "chm.tif") as src:
        chm = src.read(1).astype("float32")
        if src.nodata is not None:
            chm[chm == src.nodata] = np.nan
        t_chm = src.transform
    ndvi, grilla = leer_ndvi(a.ndvi, resolucion=cfg["proceso"]["resolucion_m"])
    assert ndvi.shape == chm.shape and grilla.transform.almost_equals(t_chm), "CHM y NDVI no comparten grilla"
    px = grilla.px
    chm_s = suavizar(chm, cfg["copas"]["suavizado_m"] / px)
    valido = np.isfinite(ndvi) & np.isfinite(chm)
    copa = valido & (chm > cfg["copas"]["altura_min_m"]) & (ndvi > cfg["copas"]["ndvi_min"])

    cu = gpd.read_file(finca_dir / "limites" / "cuarteles.gpkg").to_crs(grilla.crs)
    corr = gpd.read_file(vuelo / "correcciones.gpkg").to_crs(grilla.crs).dropna(subset=["tipo"])
    corr = gpd.sjoin(corr, cu[["cuartel", "geometry"]]).drop(columns="index_right")
    antes_a = gpd.read_file(an / "arboles.gpkg").to_crs(grilla.crs)
    antes_f = gpd.read_file(an / "faltas.gpkg").to_crs(grilla.crs)
    lab = rasterizar(cu, grilla)
    sel_cu = a.cuarteles or sorted(corr["cuartel"].unique())

    for c in sel_cu:
        fila = cu[cu.cuartel == c].iloc[0]
        sel_full = valido & (lab == c)
        rs, cs = np.nonzero(sel_full.any(axis=1))[0], np.nonzero(sel_full.any(axis=0))[0]
        sl = (slice(rs[0], rs[-1] + 1), slice(cs[0], cs[-1] + 1))
        sub = grilla.__class__(grilla.transform * grilla.transform.translation(cs[0], rs[0]),
                               grilla.crs, rs[-1] + 1 - rs[0], cs[-1] + 1 - cs[0])
        _, arb, fal, _, inf = procesar_cuartel(c, fila.geometry, sel_full[sl], copa[sl], chm_s[sl], sub, cfg,
                                               corr=None, ndvi_s=ndvi[sl], log=lambda m: None)
        A = gpd.GeoSeries(gpd.points_from_xy([x["x"] for x in arb], [x["y"] for x in arb]), crs=grilla.crs)
        F = gpd.GeoSeries(gpd.points_from_xy([x["x"] for x in fal], [x["y"] for x in fal]), crs=grilla.crs)
        orig_a = np.array([x["origen"] for x in arb])

        def hay(serie, g):
            return len(serie) > 0 and float(serie.distance(g).min()) < a.radio

        cc = corr[corr.cuartel == c]
        print(f"\n=== Cuartel {c}: {len(arb)} árboles ({(orig_a == 'marco').sum()} por marco, "
              f"{(orig_a == 'marco_chico').sum()} chicos), {len(fal)} faltas · antes "
              f"{(antes_a.cuartel == c).sum()} árboles, {(antes_f.cuartel == c).sum()} faltas")
        tot_ok = tot = 0
        for tipo, quiero_a, quiero_f in (("agregar_arbol", True, None), ("quitar_arbol", False, None),
                                         ("agregar_falta", None, True), ("quitar_falta", None, False)):
            g = cc[cc.tipo == tipo].geometry
            if not len(g):
                continue
            ok = 0
            fallas = []
            for p in g:
                bien = (hay(A, p) == quiero_a) if quiero_a is not None else (hay(F, p) == quiero_f)
                ok += bien
                if not bien:
                    fallas.append(f"E {p.x:.1f} N {p.y:.1f}")
            tot_ok += ok
            tot += len(g)
            print(f"  {tipo:14s} {ok:3d}/{len(g):3d} resueltas sin tocar"
                  + (f" · faltan: {', '.join(fallas[:6])}{' …' if len(fallas) > 6 else ''}" if fallas else ""))
        # faltas automáticas de la corrida anterior que el usuario NO quitó = faltas confirmadas
        qf = cc[cc.tipo.isin(["quitar_falta", "agregar_arbol"])].geometry
        conf = [p for p in antes_f[antes_f.cuartel == c].geometry if not hay(qf, p)]
        ok = sum(hay(F, p) for p in conf)
        tot_ok += ok
        tot += len(conf)
        perdidas = [f"E {p.x:.1f} N {p.y:.1f}" for p in conf if not hay(F, p)]
        print(f"  falta_confirm. {ok:3d}/{len(conf):3d} se mantienen"
              + (f" · perdidas: {', '.join(perdidas[:6])}" if perdidas else ""))
        print(f"  TOTAL          {tot_ok:3d}/{tot:3d} ({100 * tot_ok / max(tot, 1):.0f} %) coincide con la revisión manual")
        # cambios nuevos que el usuario no pidió (en todo el cuartel)
        aa = antes_a[antes_a.cuartel == c].geometry
        nuevos_a = [p for p in A if not hay(aa, p) and not hay(cc.geometry, p)]
        ff = antes_f[antes_f.cuartel == c].geometry
        nuevas_f = [p for p in F if not hay(ff, p) and not hay(cc.geometry, p)]
        print(f"  NUEVOS no pedidos: {len(nuevos_a)} árboles, {len(nuevas_f)} faltas (revisar si el cuartel está revisado)")
        for p in (nuevos_a + nuevas_f)[:8]:
            print(f"     E {p.x:.1f} N {p.y:.1f}")


if __name__ == "__main__":
    main()
