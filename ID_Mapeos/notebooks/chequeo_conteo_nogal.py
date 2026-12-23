"""Chequeo del conteo de nogal Pircas después de las correcciones de Charly.
Genera 03_analisis/a_revisar.gpkg (+ csv) con puntos sospechosos para revisar en QGIS."""
import sys
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd
from scipy.spatial import cKDTree
from shapely.geometry import Point

v = Path(sys.argv[1])
an = v / "03_analisis"
arb = gpd.read_file(an / "arboles.gpkg")
fal = gpd.read_file(an / "faltas.gpkg")
hil = gpd.read_file(an / "hileras.gpkg")
corr = gpd.read_file(v / "correcciones.gpkg").to_crs(arb.crs)
cu = gpd.read_file(v.parents[1] / "limites" / "cuarteles.gpkg").to_crs(arb.crs)
tab = pd.read_csv(an / "tabla_cuarteles.csv")
print(arb.columns.tolist()); print(fal.columns.tolist()); print(hil.columns.tolist()); print(tab.columns.tolist())

A = np.c_[arb.geometry.x, arb.geometry.y]
F = np.c_[fal.geometry.x, fal.geometry.y]
ta, tf = cKDTree(A), cKDTree(F)
out = []

def add(x, y, c, motivo):
    out.append(dict(cuartel=c, motivo=motivo, geometry=Point(x, y)))

# distancia entre plantas por cuartel (de la tabla o del vecino más cercano)
dmed = {}
for c, g in arb.groupby("cuartel"):
    d, _ = cKDTree(np.c_[g.geometry.x, g.geometry.y]).query(np.c_[g.geometry.x, g.geometry.y], k=2)
    dmed[c] = float(np.median(d[:, 1]))
dpl = dict(zip(tab.cuartel, tab.distancia_plantas_m))
print("dist plantas tabla:", dpl)
print("dist mediana vecino por cuartel:", {k: round(v_, 2) for k, v_ in dmed.items()})

# 1) faltas marcadas a mano que todavía tienen un árbol contado al lado
for r in corr[corr.tipo == "agregar_falta"].itertuples():
    d, i = ta.query([r.geometry.x, r.geometry.y])
    c = arb.cuartel.iloc[i]
    if d < 0.4 * dmed.get(c, 5):
        add(r.geometry.x, r.geometry.y, c, "falta marcada a mano, pero sigue contado un árbol al lado")

# 2) árboles demasiado juntos (posible doble conteo)
pares = ta.query_pairs(1.5)
for i, j in pares:
    c = arb.cuartel.iloc[i]
    if arb.cuartel.iloc[j] != c:
        continue
    if np.hypot(*(A[i] - A[j])) < 0.35 * dmed[c]:
        x, y = (A[i] + A[j]) / 2
        add(x, y, c, "dos árboles muy juntos (¿contado dos veces?)")

# árbol y falta en el mismo lugar
for i, (x, y) in enumerate(F):
    d, k = ta.query([x, y])
    c = fal.cuartel.iloc[i]
    if d < 0.4 * dmed.get(c, 5) and fal.origen.iloc[i] != "manual":
        add(x, y, c, "falta automática con un árbol contado al lado")

# 3) huecos en hileras sin árbol ni falta: sobre cada línea de hilera del proceso, tramos > 1.6 × distancia
for hrow in hil.itertuples():
    c, h, ln = hrow.cuartel, hrow.hilera, hrow.geometry
    dp = dpl[c]
    pol = cu[cu.cuartel == c].geometry.iloc[0].buffer(-1.0)
    pts = list(arb[(arb.cuartel == c) & (arb.hilera == h)].geometry) + list(fal[(fal.cuartel == c) & (fal.hilera == h)].geometry)
    if len(pts) < 2:
        continue
    t = np.sort([ln.project(p) for p in pts])
    for a_, b_ in zip(t[:-1], t[1:]):
        if b_ - a_ > 1.6 * dp:
            n = int(round((b_ - a_) / dp)) - 1
            for k in range(1, n + 1):
                q = ln.interpolate(a_ + k * (b_ - a_) / (n + 1))
                if pol.contains(q):
                    add(q.x, q.y, c, "hueco en la hilera sin árbol ni falta")

r = gpd.GeoDataFrame(out, crs=arb.crs)
r = r.sjoin(cu[["cuartel", "geometry"]].rename(columns={"cuartel": "c2"}), how="left").drop(columns="index_right")
r["revisado"] = r.within(corr.buffer(dmed.get(1, 5) * 2).union_all()) if len(corr) else False
print(r.groupby(["cuartel", "motivo"]).size().unstack(fill_value=0).T.to_string())
print("en zonas que revisaste (correcciones cerca):", int(r.revisado.sum()), "de", len(r))
r.to_file(an / "a_revisar.gpkg", layer="a_revisar", driver="GPKG")
r.drop(columns="geometry").assign(x=r.geometry.x.round(2), y=r.geometry.y.round(2)).to_csv(an / "a_revisar.csv", index=False)
