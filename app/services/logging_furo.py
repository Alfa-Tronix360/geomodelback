"""FX-I-04: cálculo automático por furo a partir do logging dos intervalos.

- profundidade do topo do kimberlito: o intervalo marcado com o contacto «topo do kimberlito» ou,
  sem marca, o primeiro intervalo com litologia kimberlítica (tufo, brechas TKB/VK, HK, fácies de cratera);
- espessura de cobertura: o fim do intervalo marcado «base da cobertura» ou, sem marca, o fim da
  sequência de cobertura a partir da superfície (areias do Kalahari, formação Calonda, laterite).

As profundidades são ao longo do furo (m), como no logging.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common import normalizar
from app.models import DrillInterval, Lithology

KIMBERLITO_CODIGOS = {"TK", "TKB", "VK", "HK", "CRA-EPI", "CRA-PIR"}
KIMBERLITO_TERMOS = ("kimberl", "cratera", "tkb", "hipabiss")
COBERTURA_CODIGOS = {"KAL", "CAL", "LAT"}
COBERTURA_TERMOS = ("kalahari", "calonda", "laterite", "cobertura")


def _e(litologia: Lithology | None, codigos: set[str], termos: tuple[str, ...]) -> bool:
    if litologia is None:
        return False
    if litologia.codigo.upper() in codigos:
        return True
    nome = normalizar(litologia.nome)
    return any(t in nome for t in termos)


def calcular(db: Session, drill_hole_id: str) -> dict:
    intervalos = list(db.scalars(select(DrillInterval).where(DrillInterval.drill_hole_id == drill_hole_id)
                                 .order_by(DrillInterval.de)))
    litologias = {l.id: l for l in db.scalars(select(Lithology).where(
        Lithology.id.in_({i.lithology_id for i in intervalos if i.lithology_id})))} if intervalos else {}

    topo = next((i.de for i in intervalos if i.contacto == "topo_kimberlito"), None)
    if topo is None:
        topo = next((i.de for i in intervalos
                     if _e(litologias.get(i.lithology_id), KIMBERLITO_CODIGOS, KIMBERLITO_TERMOS)), None)

    cobertura = next((i.ate for i in intervalos if i.contacto == "base_cobertura"), None)
    if cobertura is None and intervalos and intervalos[0].de <= 0.01:
        fim = None
        for i in intervalos:
            if fim is not None and abs(i.de - fim) > 0.01:
                break  # lacuna no logging: não se assume que a cobertura continua
            if not _e(litologias.get(i.lithology_id), COBERTURA_CODIGOS, COBERTURA_TERMOS):
                break
            fim = i.ate
        cobertura = fim
    return {"espessura_cobertura": round(cobertura, 2) if cobertura is not None else None,
            "topo_kimberlito": round(topo, 2) if topo is not None else None}
