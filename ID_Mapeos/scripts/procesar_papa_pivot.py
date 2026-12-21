"""Cuartel 9 (papa, pivot) - comparación de dos vuelos (70 y 120 DDP).

Correr con el Python de QGIS (tiene GDAL, numpy, scipy, Pillow).
Entrada: grillas ya llevadas a UTM 19S con gdalwarp (ver README_proceso.txt):
  ndvi1_10.tif / ndvi2s_10.tif  NDVI a 10 cm (vuelo 2 corrido +2,125 m E y +3,0 m N para alinearlo al vuelo 1)
  rgb1_25.tif  / rgb2s_25.tif   RGB a 25 cm, misma corrección
Salida: carpeta del visor y carpeta de capas SIG.
"""
import json, os, sys, datetime
import numpy as np
from scipy import ndimage as ndi
from osgeo import gdal, osr
from PIL import Image

gdal.UseExceptions()
W = sys.argv[1]            # carpeta con las grillas intermedias
VIS = sys.argv[2]          # carpeta del visor
SIG = sys.argv[3]          # carpeta de capas SIG
os.makedirs(VIS, exist_ok=True); os.makedirs(SIG, exist_ok=True)

X0, Y1 = 494640.0, 6235976.0          # esquina NO de la grilla común
CE, CN = 495093.5, 6235517.5          # torre del pivot (medida en el RGB)
R_CULT = 394.0                        # radio útil (borde de cultivo ~398 m, menos 4 m)
R_CENT = 22.0                         # se excluye la platea de la torre
MEDIA = 420.0                         # medio lado del recorte del visor
PX = 0.5                              # grilla de datos del visor
VENT = 5                              # ventana de "tamaño de planta": 5 celdas = 2,5 m
SHIFT_V2 = (2.125, 3.0)               # corrección aplicada al vuelo 2 (E, N) en m
VUELOS = ['70 DDP', '120 DDP']

# ---------- recorte de la grilla común ----------
c0 = int(round((CE - MEDIA - X0) / PX)); r0 = int(round((Y1 - (CN + MEDIA)) / PX)); n = int(2 * MEDIA / PX)
xmin, ymax = X0 + c0 * PX, Y1 - r0 * PX

def leer10(f):
    a = gdal.Open(os.path.join(W, f)).ReadAsArray().astype(np.float32)
    return a[r0 * 5:(r0 + n) * 5, c0 * 5:(c0 + n) * 5]

yy, xx = np.mgrid[0:n, 0:n]
E = xmin + (xx + .5) * PX; N = ymax - (yy + .5) * PX
rad = np.hypot(E - CE, N - CN); az = (np.degrees(np.arctan2(E - CE, N - CN)) + 360) % 360
dentro = (rad <= R_CULT) & (rad >= R_CENT)
sector = np.where(dentro, ((az + 22.5) // 45).astype(int) % 8 + 1, 0)
NOM_SEC = ['N', 'NE', 'E', 'SE', 'S', 'SO', 'O', 'NO']

def otsu(v):
    h, e = np.histogram(v, 200, (0, 1)); c = (e[:-1] + e[1:]) / 2
    w0 = np.cumsum(h); w1 = w0[-1] - w0; m0 = np.cumsum(h * c); mt = m0[-1]
    mu0 = m0 / np.maximum(w0, 1); mu1 = (mt - m0) / np.maximum(w1, 1)
    return float(c[np.argmax(w0 * w1 * (mu0 - mu1) ** 2)])

def a_celdas(a, veg):
    v = a > 0
    s = np.where(v, a, 0).reshape(n, 5, n, 5).sum((1, 3)); k = v.reshape(n, 5, n, 5).sum((1, 3))
    kv = (v & veg).reshape(n, 5, n, 5).sum((1, 3))
    nd = np.where(k > 0, s / np.maximum(k, 1), np.nan); cov = np.where(k > 0, kv / np.maximum(k, 1), np.nan)
    return nd, cov

def suave(x, ok):
    """media móvil de VENT x VENT celdas que ignora huecos"""
    xv = np.where(ok, x, 0.0); w = ok.astype(np.float32)
    s = ndi.uniform_filter(xv, VENT); c = ndi.uniform_filter(w, VENT)
    return np.where(ok & (c > .3), s / np.maximum(c, 1e-6), np.nan)

ND, COV, UMB, RAW10 = [], [], [], []
for f in ['ndvi1_10.tif', 'ndvi2s_10.tif']:
    a = leer10(f)
    dentro10 = np.repeat(np.repeat(dentro, 5, 0), 5, 1)
    u = 0.5; UMB.append(u)   # sin pico de suelo a 10 cm: umbral fijo de vegetación
    nd, cov = a_celdas(a, a > u); ND.append(nd); COV.append(cov)
    del a, dentro10

# celdas sin cultivo (caminos, huellas de rueda, fallas grandes): poco verde a 1,5 m aun a los 120 días
n2_15 = ndi.uniform_filter(np.nan_to_num(ND[1]), 3)
sin_cult = dentro & (n2_15 < 0.45)

def huellas(nd, L=30):
    """líneas finas y largas más bajas que su entorno: ruedas del pivot, tractor, caminos"""
    nd = np.nan_to_num(nd); d = np.clip(ndi.uniform_filter(nd, 7) - nd, 0, None); best = np.zeros_like(d)
    for ang in np.arange(0, 180, 6):                       # media a lo largo de 15 m en 30 orientaciones
        b = ndi.rotate(ndi.uniform_filter1d(ndi.rotate(d, ang, order=1), L, axis=0), -ang, order=1)
        y0 = (b.shape[0] - n) // 2; x0 = (b.shape[1] - n) // 2; best = np.maximum(best, b[y0:y0 + n, x0:x0 + n])
    m = (best > .045) & (d > .025) & dentro
    m &= ~ndi.binary_dilation(ndi.uniform_filter(m.astype(np.float32), 11) > .42, iterations=2)   # fuera manchas
    lab, k = ndi.label(m, np.ones((3, 3))); keep = np.zeros(k + 1, bool)
    for j, s_ in enumerate(ndi.find_objects(lab), 1):
        keep[j] = np.hypot(s_[0].stop - s_[0].start, s_[1].stop - s_[1].start) * PX >= 20
    return ndi.binary_dilation(keep[lab], np.ones((3, 3)))
TRK = [huellas(ND[i]) for i in range(2)]
huella = dentro & (TRK[0] | TRK[1]) & ~sin_cult
print('huellas %', 100 * huella.sum() / dentro.sum(), [100 * t[dentro].mean() for t in TRK])
sin_cult = sin_cult | huella
ok = dentro & ~sin_cult & np.isfinite(ND[0]) & np.isfinite(ND[1])
TAM = [suave(ND[i], ok) for i in range(2)]
for i in range(2): TAM[i][~ok] = np.nan

def pct(x, q): return float(np.nanpercentile(x[ok], q))
TERC = [[pct(TAM[i], 100 / 3), pct(TAM[i], 200 / 3)] for i in range(2)]
print('umbral', UMB, 'terciles', TERC, 'sin cultivo %', 100 * sin_cult.sum() / dentro.sum())

def clase(t, c): return np.where(np.isfinite(t), 1 + (t >= c[0]).astype(int) + (t >= c[1]).astype(int), 0)
CL = [clase(TAM[i], TERC[i]) for i in range(2)]
CLF = clase(TAM[1], TERC[0])                       # vuelo 2 con los cortes del vuelo 1
ha = PX * PX / 1e4

# ---------- tabla por sector ----------
def resumen(sel):
    r = {'superficie_ha': round(float(dentro[sel].sum() * ha), 2),
         'excluido_ha': round(float(sin_cult[sel].sum() * ha), 2)}
    for i, v in enumerate(['v1', 'v2']):
        s = sel & ok
        r[f'ndvi_{v}'] = round(float(np.nanmean(ND[i][s])), 3)
        r[f'cobertura_{v}_pct'] = round(float(100 * np.nanmean(COV[i][s])), 1)
        r[f'ndvi_{v}_p10'] = round(float(np.nanpercentile(TAM[i][s], 10)), 3)
        r[f'ndvi_{v}_p90'] = round(float(np.nanpercentile(TAM[i][s], 90)), 3)
        for k, nm in enumerate(['chica', 'mediana', 'grande'], 1):
            r[f'{nm}_{v}_pct'] = round(float(100 * (CL[i][s] == k).mean()), 1)
    s = sel & ok
    r['delta_ndvi'] = round(r['ndvi_v2'] - r['ndvi_v1'], 3)
    r['chicas_que_siguen_chicas_pct'] = round(float(100 * ((CL[0][s] == 1) & (CL[1][s] == 1)).sum() / max((CL[0][s] == 1).sum(), 1)), 1)
    return r

SECT = []
for k in range(1, 9):
    r = resumen(sector == k); r = {'sector': NOM_SEC[k - 1], **r}; SECT.append(r)
TOT = {'sector': 'Pivot', **resumen(dentro)}
import csv
with open(os.path.join(SIG, 'tabla_sectores_cuartel9.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.DictWriter(fh, fieldnames=list(TOT.keys()), delimiter=';'); w.writeheader()
    for r in SECT + [TOT]: w.writerow({k: (str(v).replace('.', ',') if isinstance(v, float) else v) for k, v in r.items()})

# ---------- capas SIG ----------
drv = gdal.GetDriverByName('GTiff'); sr = osr.SpatialReference(); sr.ImportFromEPSG(32719)
def guardar(nombre, arr, tipo, nodata):
    d = drv.Create(os.path.join(SIG, nombre), n, n, 1, tipo, ['COMPRESS=DEFLATE', 'TILED=YES'])
    d.SetGeoTransform((xmin, PX, 0, ymax, 0, -PX)); d.SetProjection(sr.ExportToWkt())
    b = d.GetRasterBand(1); b.SetNoDataValue(nodata); b.WriteArray(arr); d = None
guardar('clases_tamano_70ddp.tif', CL[0].astype(np.uint8), gdal.GDT_Byte, 0)
guardar('clases_tamano_120ddp.tif', CL[1].astype(np.uint8), gdal.GDT_Byte, 0)
guardar('transicion_70a120.tif', np.where(ok, CL[0] * 10 + CL[1], 0).astype(np.uint8), gdal.GDT_Byte, 0)
guardar('ndvi_tamano_70ddp.tif', np.where(ok, TAM[0], -9).astype(np.float32), gdal.GDT_Float32, -9)
guardar('ndvi_tamano_120ddp.tif', np.where(ok, TAM[1], -9).astype(np.float32), gdal.GDT_Float32, -9)
guardar('cambio_ndvi_70a120.tif', np.where(ok, TAM[1] - TAM[0], -9).astype(np.float32), gdal.GDT_Float32, -9)

# ---------- imágenes del visor ----------
def q(v):  # NDVI -> 1..255 (0 = sin dato), mismo código que los visores anteriores
    return np.where(np.isfinite(v), 1 + np.clip(np.round((v + .2) / 1.1 * 254), 0, 254), 0).astype(np.uint8)
def qp(v): return np.where(np.isfinite(v), np.clip(np.round(v * 250), 0, 250), 0).astype(np.uint8)
nd_vis = [np.where(dentro | (rad <= R_CULT + 30), ND[i], np.nan) for i in range(2)]
Image.fromarray(np.dstack([q(nd_vis[0]), q(nd_vis[1]), qp(np.where(dentro, COV[0], np.nan))])).save(os.path.join(VIS, 'datos1.png'), optimize=True)
cod_t = [np.where(ok, q(TAM[i]), 0) for i in range(2)]
flags = np.where(sin_cult & ~huella, 1, 0) + np.where(huella, 2, 0)
Image.fromarray(np.dstack([cod_t[0], cod_t[1], qp(np.where(dentro, COV[1], np.nan))])).save(os.path.join(VIS, 'datos2.png'), optimize=True)
Image.fromarray(flags.astype(np.uint8) * 100).save(os.path.join(VIS, 'datos3.png'), optimize=True)

PAL = [[165, 0, 38], [215, 48, 39], [244, 109, 67], [253, 174, 97], [254, 224, 139], [217, 239, 139], [166, 217, 106], [102, 189, 99], [26, 152, 80], [0, 104, 55]]
RNG = [0.2, 0.9]
def color(v, pal, lo, hi):
    t = np.clip((np.nan_to_num(v, nan=lo) - lo) / (hi - lo), 0, 1) * (len(pal) - 1); i = np.floor(t).astype(int); i2 = np.minimum(i + 1, len(pal) - 1); f = (t - i)[..., None]
    P = np.array(pal, np.float32); rgb = P[i] * (1 - f) + P[i2] * f
    al = np.isfinite(v) * 255
    return Image.fromarray(np.dstack([np.nan_to_num(rgb).astype(np.uint8), al.astype(np.uint8)]), 'RGBA')
PAL_D = [[140, 81, 10], [216, 179, 101], [246, 232, 195], [245, 245, 245], [199, 234, 229], [90, 180, 172], [1, 102, 94]]

def rgbjpg(f, sal):
    a = gdal.Open(os.path.join(W, f)).ReadAsArray()
    k0, j0, m = int(round((xmin - X0) / .25)), int(round((Y1 - ymax) / .25)), n * 2
    a = a[:3, j0:j0 + m, k0:k0 + m].transpose(1, 2, 0)
    Image.fromarray(np.ascontiguousarray(a)).save(os.path.join(VIS, sal), quality=82, optimize=True)
rgbjpg('rgb1_25.tif', 'rgb1.jpg'); rgbjpg('rgb2s_25.tif', 'rgb2.jpg')

# ---------- histogramas exactos por sector ----------
BINS = np.round(np.arange(0.2, 0.951, 0.01), 3)
def hist(i, sel):
    v = TAM[i][sel & ok]; return np.histogram(np.clip(v, BINS[0], BINS[-1] - 1e-6), BINS)[0].tolist()

# ---------- recortes de control (20 x 20 m) ----------
B = 40
bl = [(r, c) for r in range(0, n - B, B // 2) for c in range(0, n - B, B // 2)]
cand = []
for r, c in bl:
    sl = (slice(r, r + B), slice(c, c + B))
    if not (dentro[sl].all() and rad[sl].max() < R_CULT - 20 and rad[sl].min() > 50): continue
    if sin_cult[sl].mean() > .25: continue
    cand.append((r, c, np.nanmean(TAM[0][sl]), np.nanmean(TAM[1][sl])))
cand = np.array(cand)
from scipy.stats import rankdata
p1 = rankdata(cand[:, 2]) / len(cand); p2 = rankdata(cand[:, 3]) / len(cand)
crit = [('Chica en los dos vuelos', -(p1 + p2)), ('Grande en los dos vuelos', p1 + p2),
        ('Mejoró: de chica a grande', p2 - p1), ('Se quedó: de grande a chica', p1 - p2),
        ('Mediana típica', -np.abs(p1 - .5) - np.abs(p2 - .5))]
RECS, usados = [], []
for nom, sc in crit:
    for j in np.argsort(-sc):
        r, c = cand[j, :2]
        if all(np.hypot(r - u[0], c - u[1]) * PX > 80 for u in usados): break
    usados.append((r, c)); r, c = int(r), int(c)
    RECS.append({'nombre': nom, 'fila': r, 'col': c, 'lado': B,
                 'E': xmin + (c + B / 2) * PX, 'N': ymax - (r + B / 2) * PX,
                 'ndvi': [round(float(cand[j, 2]), 3), round(float(cand[j, 3]), 3)],
                 'cov': [round(float(np.nanmean(COV[0][r:r + B, c:c + B]) * 100), 1), round(float(np.nanmean(COV[1][r:r + B, c:c + B]) * 100), 1)]})
with open(os.path.join(W, 'recortes.txt'), 'w', newline='') as fh:
    for i, rc in enumerate(RECS, 1):
        fh.write(f"{i} {rc['E'] - 10} {rc['N'] + 10} {rc['E'] + 10} {rc['N'] - 10}\n")

D = {
    'lote': 'Simplot · Cuartel 9 (pivot) · papa', 'vuelos': VUELOS,
    'ancho': n, 'alto': n, 'px_m': PX, 'xmin': xmin, 'ymax': ymax, 'crs': 'WGS 84 / UTM 19S (EPSG:32719)',
    'centro_px': [(CE - xmin) / PX, (ymax - CN) / PX], 'r_px': R_CULT / PX, 'r_centro_px': R_CENT / PX,
    'ventana_m': VENT * PX, 'umbral_suelo': [round(u, 3) for u in UMB], 'terciles': [[round(x, 3) for x in t] for t in TERC],
    'rango_ndvi': RNG, 'paleta': PAL, 'paleta_cambio': PAL_D, 'rango_cambio': [-.25, .25],
    'bins': BINS.tolist(), 'sectores': NOM_SEC,
    'hist': {'0': [hist(0, dentro), hist(1, dentro)], **{str(k): [hist(0, sector == k), hist(1, sector == k)] for k in range(1, 9)}},
    'tabla': SECT, 'total': TOT, 'recortes': RECS, 'corrimiento_v2_m': SHIFT_V2,
    'fuentes': {'ndvi': 'NDVI (1).tif / NDVI (2).tif', 'rgb': 'result (1).tif / result (2).tif'},
    'generado': datetime.date.today().strftime('%d/%m/%Y')}
with open(os.path.join(VIS, 'datos.json'), 'w', encoding='utf-8') as fh: json.dump(D, fh, ensure_ascii=False, separators=(',', ':'))
print(json.dumps(TOT, ensure_ascii=False))
for r in RECS: print(r)
