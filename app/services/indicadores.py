"""Indicadores (KPI) calculados numa só consulta partilhada — F1-04.

O Dashboard, o detalhe do projecto e o ecrã Recursos mostravam números diferentes para o mesmo
dado (ex.: "Tonelagem 0,0 t" no Dashboard e 99 t em Recursos). Todos passam a usar esta função,
com as mesmas regras:

- tonelagem estimada = soma das estimativas não rejeitadas; a parte validada/aprovada vem à parte;
- metal contido é agrupado por commodity e unidade (não se somam toneladas de Cu com onças de Au);
- amostras analisadas = amostras no estado "analisada" (o estado acompanha os resultados — F1-05).
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AssayResult, DrillHole, GeologicalModel, Project, ResourceEstimate, Sample, Target
from app.services.geo import unidade_metal

ESTADOS_VALIDADOS = ("validado", "aprovado")


def _contar(db: Session, consulta) -> int:
    return int(db.scalar(select(func.count()).select_from(consulta.subquery())) or 0)


def indicadores(db: Session, company_id: str, project_id: str | None = None) -> dict:
    def filtro(modelo, *condicoes):
        condicoes = [modelo.company_id == company_id, *condicoes]
        if project_id:
            campo = modelo.id if modelo is Project else modelo.project_id
            condicoes.append(campo == project_id)
        return condicoes

    projectos = filtro(Project, Project.eliminado_em.is_(None))
    projectos_activos = _contar(db, select(Project.id).where(*projectos, Project.estado == "activo"))
    area = db.scalar(select(func.coalesce(func.sum(Project.area_km2), 0.0)).where(*projectos)) or 0.0

    furos = filtro(DrillHole, DrillHole.eliminado_em.is_(None))
    sondagens = _contar(db, select(DrillHole.id).where(*furos))
    metros = db.scalar(select(func.coalesce(func.sum(DrillHole.profundidade_final), 0.0))
                       .where(*furos)) or 0.0
    estados_furo = {estado: int(total) for estado, total in db.execute(
        select(DrillHole.estado, func.count(DrillHole.id)).where(*furos).group_by(DrillHole.estado))}

    amostras_cond = filtro(Sample, Sample.eliminado_em.is_(None))
    estados_amostra = {estado: int(total) for estado, total in db.execute(
        select(Sample.estado, func.count(Sample.id)).where(*amostras_cond).group_by(Sample.estado))}
    amostras = sum(estados_amostra.values())

    resultados_cond = [AssayResult.company_id == company_id]
    if project_id:
        resultados_cond.append(AssayResult.sample_id.in_(
            select(Sample.id).where(Sample.project_id == project_id, Sample.eliminado_em.is_(None))))
    resultados = _contar(db, select(AssayResult.id).where(*resultados_cond))
    validados = _contar(db, select(AssayResult.id).where(*resultados_cond, AssayResult.estado == "validado"))

    modelos_cond = filtro(GeologicalModel, GeologicalModel.eliminado_em.is_(None))
    modelos = _contar(db, select(GeologicalModel.id).where(*modelos_cond))
    modelos_validados = _contar(db, select(GeologicalModel.id).where(
        *modelos_cond, GeologicalModel.estado == "validado"))

    estimativas = list(db.scalars(select(ResourceEstimate).where(*filtro(ResourceEstimate))))
    consideradas = [e for e in estimativas if e.estado != "rejeitado"]
    tonelagem = sum(e.tonelagem or 0.0 for e in consideradas)
    tonelagem_validada = sum(e.tonelagem or 0.0 for e in consideradas if e.estado in ESTADOS_VALIDADOS)
    metal: dict[tuple[str, str], dict] = {}
    for e in consideradas:
        unidade = unidade_metal(e.unidade_teor)
        if e.metal_contido is None or unidade is None:
            continue
        item = metal.setdefault((e.commodity, unidade), {
            "commodity": e.commodity, "unidade": unidade, "valor": 0.0, "validado": 0.0})
        item["valor"] += e.metal_contido
        if e.estado in ESTADOS_VALIDADOS:
            item["validado"] += e.metal_contido
    metal_por_commodity = [
        {**item, "valor": round(item["valor"], 4), "validado": round(item["validado"], 4)}
        for item in sorted(metal.values(), key=lambda i: (i["commodity"], i["unidade"]))
    ]

    # F3-06: funil dos alvos — anomalias → testadas → kimberlitos → mineralizados
    estados_alvo = {estado: int(total) for estado, total in db.execute(
        select(Target.estado, func.count(Target.id)).where(*filtro(Target, Target.eliminado_em.is_(None)))
        .group_by(Target.estado))}
    def _soma(*estados):
        return sum(estados_alvo.get(e, 0) for e in estados)
    funil = {
        "anomalias": sum(estados_alvo.values()),
        "testadas": _soma("testada", "kimberlito_confirmado", "mineralizado", "esteril"),
        "kimberlitos": _soma("kimberlito_confirmado", "mineralizado", "esteril"),
        "mineralizados": _soma("mineralizado"),
        "descartados": _soma("descartado"),
    }

    minerais = db.execute(
        select(Project.mineral, func.count(Project.id), func.coalesce(func.sum(Project.area_km2), 0.0))
        .where(*projectos).group_by(Project.mineral).order_by(func.count(Project.id).desc())
    ).all()

    return {
        "projectos_activos": projectos_activos,
        "area_explorada_km2": round(float(area), 2),
        "sondagens": sondagens,
        "sondagens_concluidas": estados_furo.get("concluido", 0),
        "metros_perfurados": round(float(metros), 2),
        "amostras": amostras,
        "amostras_analisadas": estados_amostra.get("analisada", 0),
        "por_estado_amostra": estados_amostra,
        "resultados_laboratoriais": resultados,
        "resultados_validados": validados,
        "modelos_geologicos": modelos,
        "modelos_validados": modelos_validados,
        "estimativas": len(estimativas),
        "estimativas_validadas": sum(1 for e in estimativas if e.estado in ESTADOS_VALIDADOS),
        "tonelagem_total": round(tonelagem, 2),
        "tonelagem_validada": round(tonelagem_validada, 2),
        # compatibilidade: só soma metal expresso em toneladas
        "metal_contido_total": round(sum(i["valor"] for i in metal_por_commodity if i["unidade"] == "t"), 4),
        "metal_por_commodity": metal_por_commodity,
        "por_estado_sondagem": estados_furo,
        "por_estado_alvo": estados_alvo,
        "funil_alvos": funil,
        "por_mineral": [
            {"mineral": mineral or "não especificado", "projectos": int(total),
             "area_km2": round(float(area_mineral or 0), 2)}
            for mineral, total, area_mineral in minerais
        ],
    }
