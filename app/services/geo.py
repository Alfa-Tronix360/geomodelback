"""Serviços de geometria e cálculos geológicos do MVP."""
from __future__ import annotations

import math

from fastapi import HTTPException

from app.models import DrillHole, DrillSurvey
from app.schemas import PontoTrajectoria, TrajectoriaSaida

TIPOS_GEOJSON = {
    "Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon",
    "GeometryCollection", "Feature", "FeatureCollection",
}


def validar_geojson(geometria: dict | None) -> None:
    if geometria is None:
        return
    if not isinstance(geometria, dict) or geometria.get("type") not in TIPOS_GEOJSON:
        raise HTTPException(422, "Geometria inválida: indique um objecto GeoJSON com 'type' válido")
    if geometria.get("type") not in ("GeometryCollection", "Feature", "FeatureCollection") \
            and "coordinates" not in geometria:
        raise HTTPException(422, "Geometria inválida: falta 'coordinates'")


def _passo(x: float, y: float, z: float, comprimento: float, azimute: float, inclinacao: float):
    """Avança num segmento recto. Azimute em graus a partir do Norte; inclinação negativa para baixo."""
    inc = math.radians(inclinacao)
    az = math.radians(azimute)
    return (
        x + comprimento * math.cos(inc) * math.sin(az),
        y + comprimento * math.cos(inc) * math.cos(az),
        z + comprimento * math.sin(inc),
    )


def trajectoria(furo: DrillHole, surveys: list[DrillSurvey]) -> TrajectoriaSaida:
    """Trajectória 3D simplificada (tangente) a partir do collar e dos surveys.

    Convenção: x = Este, y = Norte, z = cota; azimute 0–360°; inclinação -90° (vertical para baixo)
    a +90°. Cada survey orienta o segmento até à profundidade seguinte.

    F1-08: a trajectória não pára no último survey — é extrapolada, com a última orientação conhecida
    (ou a do collar, sem surveys), até à profundidade final do furo. Assim o comprimento 3D coincide
    com a profundidade final.
    """
    if furo.x is None or furo.y is None or furo.z is None:
        raise HTTPException(409, "O furo não tem coordenadas x/y/z para calcular a trajectória")
    collar = PontoTrajectoria(profundidade=0.0, x=furo.x, y=furo.y, z=furo.z)
    ordenados = sorted(surveys, key=lambda s: s.profundidade)
    pontos = [collar]
    x, y, z = furo.x, furo.y, furo.z
    anterior = 0.0
    azimute = furo.azimute
    inclinacao = furo.inclinacao
    for survey in ordenados:
        delta = survey.profundidade - anterior
        if delta < 0:
            continue
        if delta > 0:
            x, y, z = _passo(x, y, z, delta, survey.azimute, survey.inclinacao)
        pontos.append(PontoTrajectoria(profundidade=survey.profundidade, x=round(x, 4), y=round(y, 4), z=round(z, 4)))
        anterior = survey.profundidade
        azimute, inclinacao = survey.azimute, survey.inclinacao

    final = furo.profundidade_final
    if final is not None and final > anterior + 1e-6 and (ordenados or inclinacao is not None):
        x, y, z = _passo(x, y, z, final - anterior, azimute or 0.0,
                         inclinacao if inclinacao is not None else -90.0)
        pontos.append(PontoTrajectoria(profundidade=final, x=round(x, 4), y=round(y, 4), z=round(z, 4)))
        anterior = final
    return TrajectoriaSaida(drill_hole_id=furo.id, collar=collar, comprimento=anterior, pontos=pontos)


# ---------------------------------------------------------------- estimativa de recursos
# F1-02: limites de densidade aparente (t/m³). Fora de 1,0–8,0 é fisicamente impossível para rocha
# (a galena maciça ronda 7,5) e é recusado; fora de 1,5–5,0 é invulgar e gera um aviso.
DENSIDADE_MIN, DENSIDADE_MAX = 1.0, 8.0
DENSIDADE_AVISO_MIN, DENSIDADE_AVISO_MAX = 1.5, 5.0

# F1-03: unidade do teor → (divisor para obter o metal, unidade do metal contido)
_UNIDADES_TEOR: dict[str, tuple[float, str]] = {
    "%": (100, "t"),
    "ppm": (1_000_000, "t"),
    "g/t": (1_000_000, "t"),
    "gt": (1_000_000, "t"),
    "ppb": (1_000_000_000, "t"),
    "kg/t": (1_000, "t"),
    "oz/t": (1, "oz"),
    "ct/t": (1, "ct"),
    "ct/100t": (100, "ct"),
    "ct/100 t": (100, "ct"),
}


def _unidade(unidade_teor: str | None) -> tuple[float, str] | None:
    return _UNIDADES_TEOR.get((unidade_teor or "").strip().lower())


def unidade_metal(unidade_teor: str | None) -> str | None:
    regra = _unidade(unidade_teor)
    return regra[1] if regra else None


def validar_densidade(densidade: float | None) -> None:
    if densidade is not None and not DENSIDADE_MIN <= densidade <= DENSIDADE_MAX:
        raise HTTPException(
            422, f"Densidade impossível ({densidade:g} t/m³): indique um valor entre "
                 f"{DENSIDADE_MIN:g} e {DENSIDADE_MAX:g} t/m³ (habitual 1,5–5,0)")


def avisos_estimativa(densidade: float | None) -> list[str]:
    if densidade is not None and not DENSIDADE_AVISO_MIN <= densidade <= DENSIDADE_AVISO_MAX:
        return [f"Densidade invulgar ({densidade:g} t/m³): o habitual é 1,5–5,0 t/m³. Confirme o valor."]
    return []


def validar_unidade_teor(unidade_teor: str | None) -> None:
    if _unidade(unidade_teor) is None:
        aceites = ", ".join(sorted({u for u in _UNIDADES_TEOR if u not in ("gt", "ct/100 t")}))
        raise HTTPException(422, f"Unidade de teor desconhecida '{unidade_teor}'. Use: {aceites}")


def calcular_estimativa(
    volume_m3: float | None, densidade: float | None, teor_medio: float | None, unidade_teor: str,
) -> tuple[float | None, float | None]:
    """Tonelagem = volume × densidade; metal contido = tonelagem × teor MÉDIO (F1-01).

    O teor de corte não entra no cálculo: só define o que entra na estimativa.
    O metal fica na unidade devolvida por ``unidade_metal`` (t, oz ou ct).
    """
    tonelagem = volume_m3 * densidade if volume_m3 is not None and densidade is not None else None
    metal = None
    regra = _unidade(unidade_teor)
    if tonelagem is not None and teor_medio is not None and regra is not None:
        metal = tonelagem * teor_medio / regra[0]
    return tonelagem, metal
