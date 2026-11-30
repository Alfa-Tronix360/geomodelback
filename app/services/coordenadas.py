"""Conversão de coordenadas geográficas WGS84 (latitude/longitude) para UTM.

Usa a série de Krüger (precisão milimétrica dentro do fuso). A zona UTM é escolhida
automaticamente pela longitude; o hemisfério sul usa o falso norte de 10 000 000 m.
Angola fica nos fusos 32S a 35S.
"""
from __future__ import annotations

import math
from typing import Any

_A = 6378137.0
_F = 1 / 298.257223563
_K0 = 0.9996
_N = _F / (2 - _F)
_A_RECT = _A / (1 + _N) * (1 + _N ** 2 / 4 + _N ** 4 / 64)
_ALFA = (
    _N / 2 - 2 * _N ** 2 / 3 + 5 * _N ** 3 / 16,
    13 * _N ** 2 / 48 - 3 * _N ** 3 / 5,
    61 * _N ** 3 / 240,
)
_C = 2 * math.sqrt(_N) / (1 + _N)


def zona_utm(longitude: float) -> int:
    return min(int((longitude + 180) // 6) + 1, 60)


def geo_para_utm(latitude: float, longitude: float, zona: int | None = None) -> tuple[float, float, int, str]:
    """Devolve (x_este, y_norte, zona, hemisfério 'N'/'S'). Sem ``zona``, usa a do meridiano."""
    zona = zona or zona_utm(longitude)
    meridiano = math.radians((zona - 1) * 6 - 180 + 3)
    fi = math.radians(latitude)
    dl = math.radians(longitude) - meridiano

    t = math.sinh(math.atanh(math.sin(fi)) - _C * math.atanh(_C * math.sin(fi)))
    xi = math.atan2(t, math.cos(dl))
    eta = math.atanh(math.sin(dl) / math.sqrt(1 + t * t))

    este = eta
    norte = xi
    for j, alfa in enumerate(_ALFA, start=1):
        este += alfa * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
        norte += alfa * math.sin(2 * j * xi) * math.cosh(2 * j * eta)

    x = 500000.0 + _K0 * _A_RECT * este
    y = _K0 * _A_RECT * norte
    hemisferio = "S" if latitude < 0 else "N"
    if hemisferio == "S":
        y += 10000000.0
    return round(x, 3), round(y, 3), zona, hemisferio


_BETA = (
    _N / 2 - 2 * _N ** 2 / 3 + 37 * _N ** 3 / 96,
    _N ** 2 / 48 + _N ** 3 / 15,
    17 * _N ** 3 / 480,
)
_DELTA = (
    2 * _N - 2 * _N ** 2 / 3 - 2 * _N ** 3,
    7 * _N ** 2 / 3 - 8 * _N ** 3 / 5,
    56 * _N ** 3 / 15,
)


def utm_para_geo(x: float, y: float, zona: int, hemisferio: str = "S") -> tuple[float, float]:
    """UTM → (latitude, longitude) WGS84, pela série de Krüger inversa (Fase 3)."""
    norte = y - (10000000.0 if hemisferio.upper() == "S" else 0.0)
    xi = norte / (_K0 * _A_RECT)
    eta = (x - 500000.0) / (_K0 * _A_RECT)
    xi_l, eta_l = xi, eta
    for j, beta in enumerate(_BETA, start=1):
        xi_l -= beta * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        eta_l -= beta * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
    chi = math.asin(math.sin(xi_l) / math.cosh(eta_l))
    fi = chi + sum(d * math.sin(2 * j * chi) for j, d in enumerate(_DELTA, start=1))
    meridiano = (zona - 1) * 6 - 180 + 3
    lon = meridiano + math.degrees(math.atan2(math.sinh(eta_l), math.cos(xi_l)))
    return round(math.degrees(fi), 8), round(lon, 8)


def zona_de_epsg(epsg: int | None) -> tuple[int, str] | None:
    """EPSG 327zz (UTM sul) ou 326zz (UTM norte) → (zona, hemisfério). 4326 → None (geográficas)."""
    if epsg is None:
        return None
    if 32701 <= epsg <= 32760:
        return epsg - 32700, "S"
    if 32601 <= epsg <= 32660:
        return epsg - 32600, "N"
    return None


def completar_coordenadas(valores: dict[str, Any], forcar: bool = False) -> dict[str, Any]:
    """Preenche x/y (UTM) a partir da latitude/longitude quando faltam.

    Com ``forcar`` recalcula mesmo que x/y já existam (usado quando a lat/long muda).
    """
    lat, lon = valores.get("latitude"), valores.get("longitude")
    if lat is None or lon is None:
        return valores
    if forcar or valores.get("x") is None or valores.get("y") is None:
        valores["x"], valores["y"], _, _ = geo_para_utm(lat, lon)
    return valores
