"""Carga de configuración por capas: cultivo < finca < proyecto < archivo extra."""
from __future__ import annotations

import copy
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]


def _mezclar(base: dict, encima: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (encima or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _mezclar(out[k], v)
        else:
            out[k] = v
    return out


def cargar_yaml(ruta) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def cargar_config(cultivo: str, *extras) -> dict:
    """Config del cultivo + estilo, pisada en orden por cada archivo/dict de `extras`.

    De finca.yaml / proyecto.yaml se toma solo la clave `overrides`.
    """
    cfg = cargar_yaml(RAIZ / "config" / "cultivos" / f"{cultivo}.yaml")
    cfg["estilo"] = cargar_yaml(RAIZ / "config" / "estilo_reporte.yaml")
    for e in extras:
        if e is None:
            continue
        d = e if isinstance(e, dict) else cargar_yaml(e)
        if "overrides" in d:
            d = d["overrides"] or {}
        cfg = _mezclar(cfg, d)
    return cfg
