"""Mapas PNG para reportes: escala NDVI fija (config/estilo_reporte.yaml), norte, escala, leyenda."""
from __future__ import annotations

import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import FancyArrow, Patch, Rectangle

TINTA = "#191919"
TINTA_2 = "#666666"
SERIES = ["#257de0", "#f47230", "#00b894"]   # orden categorical fijo (azul, naranja, aqua)


# ------------------------------------------------------------------ utilidades
def reducir(a: np.ndarray, f: int, modo="media") -> np.ndarray:
    """Reduce por bloques f×f (NaN-aware). `modo`: media | moda (para clases)."""
    if f <= 1:
        return a
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    b = a[:h, :w].reshape(h // f, f, w // f, f, *a.shape[2:])
    if modo == "media":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmean(b.astype("float32"), axis=(1, 3))
    if modo == "primero":
        return b[:, 0, :, 0]
    # moda de enteros pequeños
    b = b.transpose(0, 2, 1, 3).reshape(h // f, w // f, f * f)
    n = int(a.max()) + 1
    cuentas = np.stack([(b == k).sum(-1) for k in range(n)], -1)
    return cuentas.argmax(-1).astype(a.dtype)


def ventanas_control(cuarteles, grilla, lado):
    """Para cada cuartel, una ventana de `lado`×`lado` m centrada en un punto interior.

    Devuelve tuplas (fila del cuartel, slice (filas, columnas) en la grilla, extent (xmin, xmax, ymin, ymax)).
    """
    t = grilla.transform
    n = int(round(lado / t.a))
    for _, fila in cuarteles.iterrows():
        p = fila.geometry.buffer(-lado).representative_point()
        if p.is_empty:
            p = fila.geometry.representative_point()
        c0 = max(int((p.x - lado / 2 - t.c) / t.a), 0)
        r0 = max(int((p.y + lado / 2 - t.f) / t.e), 0)
        sl = (slice(r0, r0 + n), slice(c0, c0 + n))
        xa, ya = t.c + c0 * t.a, t.f + r0 * t.e
        yield fila, sl, (xa, xa + n * t.a, ya - n * t.a, ya)


def factor_vista(grilla, ancho_px_max=3200) -> int:
    return max(1, int(np.ceil(grilla.ancho / ancho_px_max)))


def _norte(ax, x=0.97, y=0.90):
    ax.annotate("N", xy=(x, y), xytext=(x, y - 0.12), xycoords="axes fraction",
                ha="center", va="center", fontsize=11, fontweight="bold", color=TINTA,
                arrowprops=dict(arrowstyle="-|>", color=TINTA, lw=1.5))


def _escala(ax, ext):
    ancho = ext[1] - ext[0]
    largo = [10, 20, 25, 50, 100, 200, 250, 500][np.searchsorted(
        [10, 20, 25, 50, 100, 200, 250, 500], ancho / 6)]
    largo = min(largo, 500)
    x0 = ext[0] + 0.03 * ancho
    y0 = ext[2] + 0.05 * (ext[3] - ext[2])
    h = 0.012 * (ext[3] - ext[2])
    ax.add_patch(Rectangle((x0, y0), largo / 2, h, color=TINTA))
    ax.add_patch(Rectangle((x0 + largo / 2, y0), largo / 2, h, facecolor="white", edgecolor=TINTA))
    ax.text(x0 + largo / 2, y0 + 2.2 * h, f"{largo:g} m", ha="center", va="bottom", fontsize=8,
            color=TINTA)


def _cuarteles(ax, cuarteles, color="black", rotulos=True):
    if cuarteles is None:
        return
    cuarteles.boundary.plot(ax=ax, color=color, lw=1.2)
    if rotulos:
        for _, r in cuarteles.iterrows():
            p = r.geometry.representative_point()
            ax.text(p.x, p.y, str(r["cuartel"]), ha="center", va="center", fontsize=14,
                    fontweight="bold", color=TINTA,
                    bbox=dict(boxstyle="circle,pad=0.3", fc="white", ec=TINTA, lw=0.8, alpha=0.85))


def figura_mapa(grilla, titulo, subtitulo, ext=None):
    ext = ext or grilla.extent()
    aspecto = (ext[1] - ext[0]) / (ext[3] - ext[2])
    ancho = 16
    fig, ax = plt.subplots(figsize=(ancho, ancho / aspecto + 1.3))
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_axis_off()
    fig.suptitle(titulo, x=0.01, ha="left", fontsize=14, fontweight="bold", color=TINTA)
    ax.set_title(subtitulo, loc="left", fontsize=9, color=TINTA_2)
    return fig, ax


def cerrar(fig, ax, ruta, dpi, ext):
    _norte(ax)
    _escala(ax, ext)
    fig.savefig(ruta, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------- mapas
def mapa_rgb(rgb, grilla, cuarteles, ruta, titulo, subtitulo, estilo):
    ext = grilla.extent()
    fig, ax = figura_mapa(grilla, titulo, subtitulo)
    a = rgb.copy()
    fondo = (a == 0).all(-1)
    a[fondo] = 255
    ax.imshow(a, extent=ext, interpolation="bilinear")
    _cuarteles(ax, cuarteles, color="yellow")
    cerrar(fig, ax, ruta, estilo["mapa"]["dpi"], ext)


def mapa_revision_cuarteles(rgb, grilla, cuarteles, filas, avisos, ruta, titulo, subtitulo, estilo):
    """RGB con cada cuartel, su número y superficie, y los avisos de control abajo."""
    ext = grilla.extent()
    fig, ax = figura_mapa(grilla, titulo, subtitulo)
    a = rgb.copy()
    a[(a == 0).all(-1)] = 255
    ax.imshow(a, extent=ext, interpolation="bilinear")
    cuarteles.boundary.plot(ax=ax, color="yellow", lw=1.6)
    sup = {f["cuartel"]: f for f in filas}
    for _, r in cuarteles.iterrows():
        p = r.geometry.representative_point()
        f = sup[int(r["cuartel"])]
        ax.text(p.x, p.y, f"{r['cuartel']}\n{f['superficie_ha']:.2f} ha".replace(".", ","),
                ha="center", va="center", fontsize=11, fontweight="bold", color=TINTA,
                bbox=dict(boxstyle="round,pad=0.35", fc="white", ec=TINTA, lw=0.8, alpha=0.9))
    texto = "Sin avisos." if not avisos else "Revisar:\n" + "\n".join(f"• {x}" for x in avisos)
    fig.text(0.01, 0.0, texto, ha="left", va="top", fontsize=10,
             color="#b3261e" if avisos else TINTA_2)
    cerrar(fig, ax, ruta, estilo["mapa"]["dpi"], ext)


def mapa_ndvi(ndvi, grilla, cuarteles, ruta, titulo, subtitulo, estilo, fondo_rgb=None,
              etiqueta="NDVI"):
    ext = grilla.extent()
    vmin, vmax = estilo["ndvi"]["rango"]
    fig, ax = figura_mapa(grilla, titulo, subtitulo)
    if fondo_rgb is not None:
        g = fondo_rgb.mean(-1)
        gris = np.dstack([0.55 * g + 0.45 * 255] * 3).astype("uint8")
        gris[(fondo_rgb == 0).all(-1)] = 255
        ax.imshow(gris, extent=ext, interpolation="bilinear")
    im = ax.imshow(ndvi, extent=ext, cmap=estilo["ndvi"]["paleta"], vmin=vmin, vmax=vmax,
                   interpolation="nearest")
    _cuarteles(ax, cuarteles)
    cb = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.04, pad=0.02, shrink=0.4)
    cb.set_label(f"{etiqueta} (escala fija {vmin:g}–{vmax:g})", color=TINTA_2, fontsize=9)
    cb.outline.set_visible(False)
    cerrar(fig, ax, ruta, estilo["mapa"]["dpi"], ext)


def mapa_vigor(clases, grilla, cuarteles, ruta, titulo, subtitulo, estilo, cortes, fondo_rgb=None):
    ext = grilla.extent()
    col = estilo["clases_vigor"]["colores"]
    nombres = ["bajo", "medio", "alto"] if len(cortes) == 2 else [f"clase {i + 1}"
                                                                  for i in range(len(cortes) + 1)]
    colores = [col.get(n, "#999999") for n in nombres]
    fig, ax = figura_mapa(grilla, titulo, subtitulo)
    if fondo_rgb is not None:
        g = fondo_rgb.mean(-1)
        gris = np.dstack([0.55 * g + 0.45 * 255] * 3).astype("uint8")
        gris[(fondo_rgb == 0).all(-1)] = 255
        ax.imshow(gris, extent=ext, interpolation="bilinear")
    cl = np.ma.masked_equal(clases, 0)
    cmap = ListedColormap(colores)
    ax.imshow(cl, extent=ext, cmap=cmap, norm=BoundaryNorm(np.arange(0.5, len(colores) + 1), len(colores)),
              interpolation="nearest")
    _cuarteles(ax, cuarteles)
    lim = [None] + list(cortes) + [None]
    etiquetas = []
    for i, n in enumerate(nombres):
        a, b = lim[i], lim[i + 1]
        rango = f"< {b:.2f}" if a is None else (f"≥ {a:.2f}" if b is None else f"{a:.2f}–{b:.2f}")
        etiquetas.append(Patch(color=colores[i], label=f"Vigor {n} (NDVI {rango})"))
    ax.legend(handles=etiquetas, loc="lower right", fontsize=9, frameon=True, framealpha=0.9)
    cerrar(fig, ax, ruta, estilo["mapa"]["dpi"], ext)


def grafico_cuarteles(tabla, ruta, titulo, subtitulo, estilo):
    """Barras agrupadas por cuartel: NDVI canopia vs sin filtrar vs interfilar."""
    cu = [str(r["cuartel"]) for r in tabla]
    series = [("NDVI canopia (sin interfilar)", "ndvi_canopia_media"),
              ("NDVI sin filtrar", "ndvi_sin_filtrar_media"),
              ("NDVI interfilar", "ndvi_interfilar_media")]
    x = np.arange(len(cu))
    w = 0.26
    fig, ax = plt.subplots(figsize=(10, 5))
    for i, (nombre, k) in enumerate(series):
        v = [r[k] for r in tabla]
        barras = ax.bar(x + (i - 1) * (w + 0.01), v, w, color=SERIES[i], label=nombre)
        if i == 0:  # etiquetas solo en la serie principal
            for b, val in zip(barras, v):
                ax.text(b.get_x() + b.get_width() / 2, val + 0.01, f"{val:.2f}", ha="center",
                        va="bottom", fontsize=9, color=TINTA)
    ax.set_xticks(x, [f"Cuartel {c}" for c in cu], color=TINTA)
    vmin, vmax = estilo["ndvi"]["rango"]
    ax.set_ylim(vmin, vmax)
    ax.set_ylabel("NDVI medio", color=TINTA_2)
    ax.tick_params(colors=TINTA_2)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    ax.yaxis.grid(True, color="#eeeeee")
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=3)
    fig.suptitle(titulo, x=0.01, ha="left", fontsize=13, fontweight="bold", color=TINTA)
    ax.set_title(subtitulo, loc="left", fontsize=9, color=TINTA_2)
    fig.savefig(ruta, dpi=estilo["mapa"]["dpi"], bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------- nogal
COL_TAMANO = {"chica": "#f4a259", "mediana": "#8cc084", "grande": "#1a6e3c"}
COL_FALTA = "#e4572e"


def _fondo_gris(ax, rgb, ext):
    g = rgb.mean(-1)
    gris = np.dstack([0.55 * g + 0.45 * 255] * 3).astype("uint8")
    gris[(rgb == 0).all(-1)] = 255
    ax.imshow(gris, extent=ext, interpolation="bilinear")


def _ms(ext, n=1):
    """Tamaño de marcador (pt²) según la escala del mapa: ~2 m de diámetro."""
    return max(0.6, (2.0 / (ext[1] - ext[0]) * 16 * 72) ** 2 * 0.5) * n


def mapa_arboles(rgb, grilla, cuarteles, arboles, faltas, ruta, titulo, subtitulo, estilo,
                 color_por="tamano", ver_arboles=True):
    """Árboles como puntos coloreados por clase de tamaño y faltas como cruces rojas."""
    ext = grilla.extent()
    fig, ax = figura_mapa(grilla, titulo, subtitulo)
    _fondo_gris(ax, rgb, ext)
    ley = []
    if ver_arboles and len(arboles):
        for k, col in COL_TAMANO.items():
            a = arboles[arboles[color_por] == k]
            ax.scatter(a["x"], a["y"], s=_ms(ext), c=col, lw=0)
            ley.append(Patch(color=col, label=f"Planta {k} ({len(a):,})".replace(",", ".")))
    if faltas is not None and len(faltas):
        ax.scatter(faltas["x"], faltas["y"], s=_ms(ext, 4), c=COL_FALTA, marker="x",
                   lw=0.8 if ver_arboles else 1.2)
        ley.append(plt.Line2D([], [], color=COL_FALTA, marker="x", ls="", label=f"Falta ({len(faltas):,})".replace(",", ".")))
    _cuarteles(ax, cuarteles)
    ax.legend(handles=ley, loc="lower right", fontsize=9, frameon=True, framealpha=0.9)
    cerrar(fig, ax, ruta, estilo["mapa"]["dpi"], ext)


def mapa_copas(valores, grilla, cuarteles, ruta, titulo, subtitulo, estilo, fondo_rgb=None,
               cmap="RdYlGn", vmin=None, vmax=None, etiqueta=""):
    """Cada copa pintada con un valor por árbol (NDVI medio, altura…)."""
    ext = grilla.extent()
    fig, ax = figura_mapa(grilla, titulo, subtitulo)
    if fondo_rgb is not None:
        _fondo_gris(ax, fondo_rgb, ext)
    im = ax.imshow(np.ma.masked_invalid(valores), extent=ext, cmap=cmap, vmin=vmin, vmax=vmax,
                   interpolation="nearest")
    _cuarteles(ax, cuarteles)
    cb = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.04, pad=0.02, shrink=0.4)
    cb.set_label(etiqueta, color=TINTA_2, fontsize=9)
    cb.outline.set_visible(False)
    cerrar(fig, ax, ruta, estilo["mapa"]["dpi"], ext)


def grafico_cuarteles_nogal(tabla, ruta, titulo, subtitulo, estilo):
    """Barras apiladas por cuartel: plantas chicas / medianas / grandes y faltas, con NDVI medio."""
    cu = [str(r["cuartel"]) for r in tabla]
    x = np.arange(len(cu))
    fig, ax = plt.subplots(figsize=(10, 5))
    base = np.zeros(len(cu))
    for k in ("grande", "mediana", "chica"):
        v = np.array([r[f"n_{k}"] for r in tabla], float)
        ax.bar(x, v, 0.6, bottom=base, color=COL_TAMANO[k], label=f"Planta {k}")
        base += v
    f = np.array([r["n_faltas"] for r in tabla], float)
    ax.bar(x, f, 0.6, bottom=base, color=COL_FALTA, label="Faltas")
    for i, r in enumerate(tabla):
        ax.text(i, base[i] + f[i], f"{r['n_arboles']:,} árb.\n{r['faltas_pct']:.1f} % faltas\nNDVI {r['ndvi_arbol_media']:.2f}"
                .replace(",", "X").replace(".", ",").replace("X", "."),
                ha="center", va="bottom", fontsize=8.5, color=TINTA)
    ax.set_xticks(x, [f"Cuartel {c}" for c in cu], color=TINTA)
    ax.set_ylabel("Posiciones de plantación", color=TINTA_2)
    ax.set_ylim(0, (base + f).max() * 1.25)
    ax.tick_params(colors=TINTA_2)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    ax.yaxis.grid(True, color="#eeeeee")
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=4)
    fig.suptitle(titulo, x=0.01, ha="left", fontsize=13, fontweight="bold", color=TINTA)
    ax.set_title(subtitulo, loc="left", fontsize=9, color=TINTA_2)
    fig.savefig(ruta, dpi=estilo["mapa"]["dpi"], bbox_inches="tight", facecolor="white")
    plt.close(fig)


def control_arboles(recortes, ruta, titulo, subtitulo, dpi=130):
    """Panel de control: RGB de alta resolución con contorno de copas, árboles y faltas."""
    n = len(recortes)
    cols = min(n, 3)
    filas = int(np.ceil(n / cols))
    fig, axs = plt.subplots(filas, cols, figsize=(6 * cols, 6.3 * filas), squeeze=False)
    for ax in axs.ravel():
        ax.set_axis_off()
    for j, r in enumerate(recortes):
        ax = axs.ravel()[j]
        ax.imshow(r["rgb"], extent=r["ext_rgb"], interpolation="bilinear")
        cp = r["copas"]
        borde = (cp != np.roll(cp, 1, 0)) | (cp != np.roll(cp, 1, 1))
        ov = np.zeros((*cp.shape, 4))
        ov[borde & (cp > 0)] = (1, 1, 0, 0.9)
        ax.imshow(ov, extent=r["ext_m"], interpolation="nearest")
        a, f = r["arboles"], r["faltas"]
        ax.scatter(a["x"], a["y"], s=22, c=[COL_TAMANO.get(t, "#fff") for t in a["tamano"]],
                   edgecolors="black", lw=0.6)
        if len(f):
            ax.scatter(f["x"], f["y"], s=90, c=COL_FALTA, marker="x", lw=2.2)
        ax.set_xlim(r["ext_rgb"][0], r["ext_rgb"][1])
        ax.set_ylim(r["ext_rgb"][2], r["ext_rgb"][3])
        ax.set_title(r["nombre"], fontsize=10, color=TINTA)
    ley = [Patch(color=c, label=f"Planta {k}") for k, c in COL_TAMANO.items()]
    ley += [plt.Line2D([], [], color=COL_FALTA, marker="x", ls="", label="Falta"),
            Patch(facecolor="none", edgecolor="yellow", label="Contorno de copa")]
    fig.legend(handles=ley, loc="lower center", ncol=5, fontsize=10, frameon=False)
    fig.suptitle(f"{titulo}\n{subtitulo}", x=0.01, ha="left", fontsize=12, color=TINTA)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(ruta, dpi=dpi, facecolor="white")
    plt.close(fig)


def control_hileras(recortes, ruta, titulo, subtitulo, dpi=150):
    """Panel de control: para cada recorte, RGB solo y RGB con canopia / maleza / bordes de franja.

    `recortes`: lista de dicts con rgb, ext_rgb, mascara, franja, ext_m, nombre.
    """
    n = len(recortes)
    fig, axs = plt.subplots(2, n, figsize=(4.2 * n, 8.8), squeeze=False)
    colores = ListedColormap(["#00000000", "#00000000", "#ff00ff", "#00e5ff"])
    for j, r in enumerate(recortes):
        for i in range(2):
            ax = axs[i, j]
            ax.imshow(r["rgb"], extent=r["ext_rgb"], interpolation="bilinear")
            ax.set_xlim(r["ext_rgb"][0], r["ext_rgb"][1])
            ax.set_ylim(r["ext_rgb"][2], r["ext_rgb"][3])
            ax.set_xticks([])
            ax.set_yticks([])
        ax = axs[1, j]
        m = r["mascara"].astype(float)
        over = np.zeros((*m.shape, 4))
        over[r["mascara"] == 3] = (0.0, 0.9, 1.0, 0.45)
        over[r["mascara"] == 2] = (1.0, 0.0, 1.0, 0.45)
        ax.imshow(over, extent=r["ext_m"], interpolation="nearest")
        ax.contour((r["franja"] > 0).astype(float), levels=[0.5], colors="yellow",
                   linewidths=0.8, extent=r["ext_m"], origin="upper")
        axs[0, j].set_title(r["nombre"], fontsize=10, color=TINTA)
    leyenda = [Patch(color=(0, 0.9, 1, 0.6), label="Canopia (franja de hilera y vegetado)"),
               Patch(color=(1, 0, 1, 0.6), label="Maleza en interfilar"),
               Patch(facecolor="none", edgecolor="yellow", label="Borde de franja de hilera")]
    fig.legend(handles=leyenda, loc="lower center", ncol=3, fontsize=10, frameon=False)
    fig.suptitle(f"{titulo}\n{subtitulo}", x=0.01, ha="left", fontsize=12, color=TINTA)
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    fig.savefig(ruta, dpi=dpi, facecolor="white")
    plt.close(fig)
