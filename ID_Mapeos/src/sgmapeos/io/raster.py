"""Lectura/escritura de rásters: NDVI a una grilla métrica y RGB remuestreado a esa grilla."""
from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject

CRS_DEFECTO = CRS.from_epsg(32719)  # UTM 19S (Mendoza)


@dataclass
class Grilla:
    """Grilla norte-arriba, píxel cuadrado, en metros."""
    transform: Affine
    crs: CRS
    alto: int
    ancho: int

    @property
    def px(self) -> float:
        return float(self.transform.a)

    def perfil(self, dtype="float32", count=1, nodata=None) -> dict:
        p = dict(driver="GTiff", height=self.alto, width=self.ancho, count=count,
                 dtype=dtype, crs=self.crs, transform=self.transform,
                 compress="deflate", tiled=True, blockxsize=512, blockysize=512)
        if nodata is not None:
            p["nodata"] = nodata
        return p

    def extent(self):
        """(xmin, xmax, ymin, ymax) para matplotlib imshow."""
        t = self.transform
        return (t.c, t.c + t.a * self.ancho, t.f + t.e * self.alto, t.f)


def _crs_metrico(src) -> CRS:
    if src.crs is None:
        raise ValueError("El ráster no tiene sistema de coordenadas (CRS).")
    if not src.crs.is_geographic:
        return src.crs
    lon = (src.bounds.left + src.bounds.right) / 2
    lat = (src.bounds.bottom + src.bounds.top) / 2
    zona = int((lon + 180) // 6) + 1
    return CRS.from_epsg((32700 if lat < 0 else 32600) + zona)


def leer_ndvi(ruta, resolucion: float | None = None) -> tuple[np.ndarray, Grilla]:
    """Lee un NDVI de 1 banda como float32 en [-1, 1], NaN = sin dato.

    Si está en geográficas lo pasa a UTM. `resolucion` (m) permite remuestrear
    (promedio) para aligerar memoria.
    """
    with rasterio.open(ruta) as src:
        if src.count >= 3:
            raise ValueError(
                f"{ruta}: tiene {src.count} bandas. Parece un NDVI *coloreado* (imagen RGB). "
                "Exportá el índice como valor (GeoTIFF de 1 banda float) desde DJI Terra / Pix4D.")
        dst_crs = _crs_metrico(src)
        ts = src.transform
        mismo = (dst_crs == src.crs and ts.b == 0 and ts.d == 0 and ts.e < 0
                 and np.isclose(ts.a, -ts.e) and resolucion in (None, ts.a))
        if mismo:
            t, w, h = ts, src.width, src.height
        else:
            t, w, h = calculate_default_transform(src.crs, dst_crs, src.width, src.height,
                                                  *src.bounds, resolution=resolucion)
            if resolucion is None:  # forzar píxel cuadrado
                t, w, h = calculate_default_transform(src.crs, dst_crs, src.width, src.height,
                                                      *src.bounds, resolution=float(abs(t.a)))
        nod = src.nodata
        if mismo:
            v = src.read(1).astype("float32")
            mask_ok = src.read_masks(1) > 0
        else:
            v = np.full((h, w), np.nan, dtype="float32")
            reproject(rasterio.band(src, 1), v, dst_transform=t, dst_crs=dst_crs,
                      dst_nodata=np.nan, resampling=Resampling.average)
            mask_ok = np.isfinite(v)
        if src.count == 2:  # gris + alfa
            alfa = np.zeros((h, w), "uint8")
            reproject(rasterio.band(src, 2), alfa, dst_transform=t, dst_crs=dst_crs,
                      resampling=Resampling.nearest)
            mask_ok &= alfa > 0
        dtype = src.dtypes[0]

    v[~mask_ok] = np.nan
    if nod is not None and np.isfinite(nod):
        v[v == nod] = np.nan
    vmax = np.nanmax(v) if np.isfinite(v).any() else 0
    if vmax > 1.5:
        if dtype == "uint16" or vmax > 255:
            warnings.warn("NDVI con valores > 1: se asume escalado x10000.")
            v = v / 10000.0
        else:
            raise ValueError(f"{ruta}: valores hasta {vmax:.0f}; no parece NDVI en [-1,1]. "
                             "Revisar exportación (¿es una imagen de visualización?).")
    v[(v < -1) | (v > 1)] = np.nan
    return v, Grilla(t, dst_crs, h, w)


def leer_rgb_en_grilla(ruta, grilla: Grilla) -> np.ndarray:
    """RGB (alto, ancho, 3) uint8 remuestreado a la grilla del NDVI. Fuera de datos = 0."""
    out = np.zeros((3, grilla.alto, grilla.ancho), dtype="float32")
    with rasterio.open(ruta) as src:
        for b in range(3):
            reproject(rasterio.band(src, b + 1), out[b], dst_transform=grilla.transform,
                      dst_crs=grilla.crs, dst_nodata=0, src_nodata=src.nodata,
                      resampling=Resampling.average)
        if src.count >= 4:  # alfa
            a = np.zeros((grilla.alto, grilla.ancho), "float32")
            reproject(rasterio.band(src, 4), a, dst_transform=grilla.transform,
                      dst_crs=grilla.crs, resampling=Resampling.average)
            out[:, a < 128] = 0
        dtype = src.dtypes[0]
    if dtype != "uint8":
        hi = np.nanpercentile(out[out > 0], 99.5) if (out > 0).any() else 1
        out = out / hi * 255
    return np.clip(out, 0, 255).astype("uint8").transpose(1, 2, 0)


def leer_banda_en_grilla(ruta, grilla: Grilla, banda: int = 1) -> np.ndarray:
    """Una banda (p. ej. DSM) como float32 remuestreada (promedio) a la grilla. NaN = sin dato."""
    out = np.full((grilla.alto, grilla.ancho), np.nan, dtype="float32")
    with rasterio.open(ruta) as src:
        reproject(rasterio.band(src, banda), out, dst_transform=grilla.transform, dst_crs=grilla.crs,
                  src_nodata=src.nodata, dst_nodata=np.nan, resampling=Resampling.average)
    return out


def leer_rgb_ventana(ruta, bounds, crs, resolucion: float) -> tuple[np.ndarray, tuple]:
    """RGB de una ventana (xmin, ymin, xmax, ymax en `crs`) a `resolucion` m.

    Para recortes de control en alta resolución sin cargar todo el ortomosaico.
    Devuelve (rgb uint8 (alto, ancho, 3), extent para imshow).
    """
    xmin, ymin, xmax, ymax = bounds
    w = int(round((xmax - xmin) / resolucion))
    h = int(round((ymax - ymin) / resolucion))
    t = Affine(resolucion, 0, xmin, 0, -resolucion, ymax)
    g = Grilla(t, crs, h, w)
    return leer_rgb_en_grilla(ruta, g), (xmin, xmax, ymin, ymax)


def guardar(ruta, arr: np.ndarray, grilla: Grilla, nodata=None):
    arr = np.asarray(arr)
    if arr.ndim == 2:
        arr = arr[None]
    perfil = grilla.perfil(dtype=str(arr.dtype), count=arr.shape[0], nodata=nodata)
    with rasterio.open(ruta, "w", **perfil) as dst:
        dst.write(arr)
