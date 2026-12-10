"""Arma el proyecto QGIS de un vuelo de nogal para revisar y corregir el conteo.

Correr con el Python de QGIS (no con el .venv):
    & "C:\\Program Files\\QGIS 3.40.11\\bin\\python-qgis-ltr.bat" scripts\\qgis\\proyecto_nogal.py
        --rgb D:\\Mapas\\Presidente\\result.tif --ndvi D:\\Mapas\\Presidente\\NDVI.tif --salida <carpeta del vuelo>

Deja <vuelo>/revision_qgis.qgz con:
- Fondo: RGB (y NDVI / altura apagados).
- Cuarteles de la finca (limites/cuarteles.gpkg) con su número: se editan acá para "marcar mejor" un cuartel.
- Resultado del proceso: árboles (color = tamaño), faltas (cruz roja), hileras (apagadas). Solo lectura:
  se regeneran en cada corrida.
- Correcciones (correcciones.gpkg del vuelo): la ÚNICA capa de puntos que se edita. Al agregar un punto
  se elige el tipo en una lista (y queda el último elegido para el próximo).
Si el RGB no tiene pirámides, las crea (archivo .ovr al lado del .tif) para que QGIS no se arrastre.
"""
import argparse
import sys
from pathlib import Path

from osgeo import gdal
gdal.UseExceptions()

from qgis.core import (Qgis, QgsApplication, QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem,
                       QgsEditorWidgetSetup, QgsFillSymbol, QgsLayerTreeGroup, QgsLineSymbol, QgsMarkerSymbol,
                       QgsPalLayerSettings, QgsProject, QgsRasterLayer, QgsRendererCategory, QgsTextFormat,
                       QgsTextBufferSettings, QgsVectorLayer, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtGui import QColor, QFont

TIPOS = [("agregar_arbol", "Agregar árbol (no lo contó)", {"name": "circle", "color": "0,200,255", "size": "3.2",
                                                            "outline_color": "black", "outline_width": "0.4"}),
         ("quitar_arbol", "Quitar árbol (contado de más)", {"name": "cross2", "color": "255,0,255", "size": "4.5",
                                                             "outline_color": "255,0,255", "outline_width": "0.9"}),
         ("agregar_falta", "Agregar falta (no la marcó)", {"name": "triangle", "color": "255,40,40", "size": "4",
                                                          "outline_color": "white", "outline_width": "0.4"}),
         ("quitar_falta", "Quitar falta (no es falta)", {"name": "square", "color": "255,200,0", "size": "3.5",
                                                         "outline_color": "black", "outline_width": "0.4"})]
COL_TAMANO = {"chica": "244,162,89", "mediana": "140,192,132", "grande": "26,110,60"}


def piramides(ruta):
    if Path(str(ruta) + ".ovr").exists():
        return
    ds = gdal.Open(str(ruta), gdal.GA_ReadOnly)
    if ds is None or ds.GetRasterBand(1).GetOverviewCount() > 0:
        return
    print(f"Creando pirámides de {Path(ruta).name} (una sola vez, unos minutos)…", flush=True)
    gdal.SetConfigOption("COMPRESS_OVERVIEW", "DEFLATE")
    gdal.SetConfigOption("GDAL_NUM_THREADS", "ALL_CPUS")
    ds.BuildOverviews("AVERAGE", [2, 4, 8, 16, 32, 64])
    ds = None


def capa_vector(ruta, nombre, capa=None):
    uri = f"{ruta}|layername={capa}" if capa else str(ruta)
    lyr = QgsVectorLayer(uri, nombre, "ogr")
    if not lyr.isValid():
        raise RuntimeError(f"No se pudo abrir {uri}")
    return lyr


def categorizado(lyr, campo, cats):
    r = QgsCategorizedSymbolRenderer(campo, [QgsRendererCategory(v, s, et) for v, s, et in cats])
    lyr.setRenderer(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rgb", required=True)
    ap.add_argument("--ndvi")
    ap.add_argument("--salida", required=True, help="carpeta del vuelo")
    ap.add_argument("--sin-piramides", action="store_true")
    a = ap.parse_args()

    vuelo = Path(a.salida).resolve()
    an = vuelo / "03_analisis"
    finca = vuelo.parent.parent
    ruta_cu = finca / "limites" / "cuarteles.gpkg"
    ruta_corr = vuelo / "correcciones.gpkg"
    for r in (ruta_cu, ruta_corr, an / "arboles.gpkg"):
        if not r.exists():
            sys.exit(f"Falta {r}: correr antes scripts/procesar_nogal.py")
    if not a.sin_piramides:
        piramides(a.rgb)

    qgs = QgsApplication([], False)
    qgs.initQgis()
    p = QgsProject.instance()
    p.setCrs(QgsCoordinateReferenceSystem("EPSG:32719"))
    p.setFilePathStorage(Qgis.FilePathType.Relative)   # rutas relativas cuando se puede
    raiz = p.layerTreeRoot()

    # --- correcciones (arriba de todo: es lo que se edita)
    corr = capa_vector(ruta_corr, "Correcciones (editar acá)", "correcciones")
    i = corr.fields().indexOf("tipo")
    corr.setEditorWidgetSetup(i, QgsEditorWidgetSetup("ValueMap", {"map": [{et: v} for v, et, _ in TIPOS]}))
    cfg = corr.editFormConfig()
    cfg.setReuseLastValue(i, True)
    corr.setEditFormConfig(cfg)
    corr.setFieldAlias(i, "Tipo de corrección")
    corr.setFieldAlias(corr.fields().indexOf("nota"), "Nota (opcional)")
    categorizado(corr, "tipo", [(v, QgsMarkerSymbol.createSimple(s), et) for v, et, s in TIPOS])
    p.addMapLayer(corr, False)
    raiz.addLayer(corr)

    # --- cuarteles
    cu = capa_vector(ruta_cu, "Cuarteles de la finca")
    cu.setRenderer(cu.renderer().__class__(QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": "255,230,0", "outline_width": "0.8"})))
    lab = QgsPalLayerSettings()
    lab.fieldName = "cuartel"
    fmt = QgsTextFormat()
    fmt.setFont(QFont("Arial", 14, QFont.Bold))
    fmt.setColor(QColor("black"))
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setColor(QColor("white"))
    buf.setSize(1.5)
    fmt.setBuffer(buf)
    lab.setFormat(fmt)
    cu.setLabeling(QgsVectorLayerSimpleLabeling(lab))
    cu.setLabelsEnabled(True)
    p.addMapLayer(cu, False)
    raiz.addLayer(cu)

    # --- resultado del proceso (solo lectura)
    g: QgsLayerTreeGroup = raiz.addGroup("Resultado del proceso (no editar: se regenera)")
    fal = capa_vector(an / "faltas.gpkg", "Faltas detectadas")
    fal.setRenderer(fal.renderer().__class__(QgsMarkerSymbol.createSimple(
        {"name": "cross2", "color": "228,87,46", "outline_color": "228,87,46", "size": "4", "outline_width": "0.8"})))
    fal.setReadOnly(True)
    arb = capa_vector(an / "arboles.gpkg", "Árboles detectados")
    categorizado(arb, "tamano", [(k, QgsMarkerSymbol.createSimple(
        {"name": "circle", "color": c, "size": "2.2", "outline_color": "black", "outline_width": "0.25"}),
        f"Planta {k}") for k, c in COL_TAMANO.items()])
    arb.setReadOnly(True)
    hil = capa_vector(an / "hileras.gpkg", "Hileras")
    hil.setRenderer(hil.renderer().__class__(QgsLineSymbol.createSimple({"color": "255,255,255,160", "width": "0.3"})))
    hil.setReadOnly(True)
    for lyr in (fal, arb, hil):
        p.addMapLayer(lyr, False)
        g.addLayer(lyr)
    g.findLayer(hil.id()).setItemVisibilityChecked(False)

    # --- fondo
    gf = raiz.addGroup("Fondo")
    rgb = QgsRasterLayer(str(Path(a.rgb).resolve()), "RGB")
    p.addMapLayer(rgb, False)
    gf.addLayer(rgb)
    extras = [(an / "chm.tif", "Altura de árboles (CHM)")]
    if a.ndvi:
        extras.append((Path(a.ndvi).resolve(), "NDVI"))
    for ruta, nombre in extras:
        if Path(ruta).exists():
            lyr = QgsRasterLayer(str(ruta), nombre)
            p.addMapLayer(lyr, False)
            gf.addLayer(lyr)
            gf.findLayer(lyr.id()).setItemVisibilityChecked(False)

    destino = vuelo / "revision_qgis.qgz"
    p.write(str(destino))
    print(f"Proyecto QGIS: {destino}")
    qgs.exitQgis()


if __name__ == "__main__":
    main()
