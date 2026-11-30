"""Indicadores (KPI) calculados numa só consulta partilhada — F1-04.

O Dashboard, o detalhe do projecto e o ecrã Recursos mostravam números diferentes para o mesmo
dado (ex.: "Tonelagem 0,0 t" no Dashboard e 99 t em Recursos). Todos passam a usar esta função,
com as mesmas regras:

- tonelagem estimada = soma das estimativas não rejeitadas; a parte validada/aprovada vem à parte;
- metal contido é agrupado por commodity e unidade (não se somam toneladas de Cu com onças de Au);
- amostras analisadas = amostras no estado "analisada" (o estado acompanha os resultados — F1-05).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AssayResult, DiamondResult, DrillHole, GeologicalModel, PlantProcessing, Project, QaqcBatch, ResourceEstimate,
    Sample, Target,
)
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
        # Fase 5: recursos por classe (estimativas não rejeitadas)
        "recursos_por_categoria": _por_categoria(estimativas),
        # FX-D-02 a FX-D-07, FX-P-04
        **operacionais(db, company_id, project_id),
        "por_mineral": [
            {"mineral": mineral or "não especificado", "projectos": int(total),
             "area_km2": round(float(area_mineral or 0), 2)}
            for mineral, total, area_mineral in minerais
        ],
    }


def _mes(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def operacionais(db: Session, company_id: str, project_id: str | None = None, hoje: date | None = None) -> dict:
    """KPI úteis do Dashboard (FX-D-02/03), camada diamantes (FX-D-05 a FX-D-07) e plano vs executado (FX-P-04).

    Os metros de um furo contam no mês em que é concluído (data de fim), como no relatório mensal (F6-02).
    """
    from app.services import diamantes as dia
    from app.services.amostras import TIPOS_BULK

    hoje = hoje or date.today()
    inicio_mes = hoje.replace(day=1)
    furos = list(db.scalars(select(DrillHole).where(
        DrillHole.company_id == company_id, DrillHole.eliminado_em.is_(None),
        *([DrillHole.project_id == project_id] if project_id else []))))

    # FX-D-02: metros no mês vs plano; furos em curso
    concluidos_mes = [f for f in furos if f.data_fim and f.data_fim >= inicio_mes and f.data_fim <= hoje]
    iniciados_mes = [f for f in furos if f.data_inicio and inicio_mes <= f.data_inicio <= hoje]
    metros_mes = sum(f.profundidade_final or 0 for f in concluidos_mes)
    plano_mes = sum(f.profundidade_prevista or 0 for f in iniciados_mes)

    # FX-D-03: metros por mês (12 meses) e por sonda
    meses = []
    ano, mes = hoje.year, hoje.month
    for _ in range(12):
        meses.append(f"{ano}-{mes:02d}")
        ano, mes = (ano, mes - 1) if mes > 1 else (ano - 1, 12)
    meses.reverse()
    por_mes = {m: 0.0 for m in meses}
    por_sonda: dict[str, float] = defaultdict(float)
    for f in furos:
        if f.data_fim and f.profundidade_final:
            chave = _mes(f.data_fim)
            if chave in por_mes:
                por_mes[chave] += f.profundidade_final
                por_sonda[f.sonda or "(sem sonda)"] += f.profundidade_final

    # FX-D-02: amostras pendentes no laboratório e há quantos dias (turnaround)
    amostras = list(db.scalars(select(Sample).where(
        Sample.company_id == company_id, Sample.eliminado_em.is_(None),
        *([Sample.project_id == project_id] if project_id else []))))
    pendentes = [a for a in amostras if a.estado in ("enviada", "recebida")]
    dias = [(hoje - (a.data_envio or a.criado_em.date())).days for a in pendentes]

    # FX-D-02: taxa de falhas QA/QC (lotes rejeitados ÷ lotes decididos)
    lotes = list(db.scalars(select(QaqcBatch).where(
        QaqcBatch.company_id == company_id, *([QaqcBatch.project_id == project_id] if project_id else []))))
    decididos = [l for l in lotes if l.estado in ("aprovado", "rejeitado")]
    rejeitados = sum(1 for l in decididos if l.estado == "rejeitado")

    # FX-D-05: amostras volumétricas, massa tratada e pendentes na lavaria
    bulk = [a for a in amostras if a.tipo in TIPOS_BULK]
    ids_bulk = [a.id for a in bulk]
    processamentos = list(db.scalars(select(PlantProcessing).where(PlantProcessing.sample_id.in_(ids_bulk)))) \
        if ids_bulk else []
    com_processamento = {p.sample_id for p in processamentos}

    # FX-D-06 / FX-D-07: quilates e teor médio por alvo; distribuição por peneira
    alvos = {t.id: t.codigo for t in db.scalars(select(Target).where(Target.company_id == company_id))}
    por_alvo: dict[tuple, dict] = defaultdict(lambda: {"ct": 0.0, "pedras": 0, "massa_t": 0.0, "amostras": 0})
    dtc: dict[str, dict] = defaultdict(lambda: {"pedras": 0, "ct": 0.0})
    ids_amostras = {a.id: a for a in amostras}
    if ids_amostras:
        for r in db.scalars(select(DiamondResult).where(DiamondResult.sample_id.in_(list(ids_amostras)))):
            t = dia.teores(db, r)
            a = ids_amostras[r.sample_id]
            g = por_alvo[(alvos.get(a.target_id) or "(sem alvo)", t["corte_inferior_mm"])]
            g["ct"] += r.peso_total_ct
            g["pedras"] += r.numero_pedras
            g["amostras"] += 1
            if t["teor_ct_t"] is not None:
                g["massa_t"] += t["massa_tratada_t"] or 0
            for classe, v in (r.distribuicao or {}).items():
                dtc[classe]["pedras"] += int(v.get("pedras") or 0)
                dtc[classe]["ct"] += float(v.get("ct") or 0)

    saida = {
        "metros_mes": round(metros_mes, 2),
        "metros_planeados_mes": round(plano_mes, 2),
        "furos_em_curso": sum(1 for f in furos if f.estado == "em_sondagem"),
        "amostras_pendentes_lab": len(pendentes),
        "turnaround_medio_dias": round(sum(dias) / len(dias), 1) if dias else None,
        "turnaround_max_dias": max(dias) if dias else None,
        "lotes_qaqc_decididos": len(decididos),
        "taxa_falhas_qaqc_pct": round(rejeitados / len(decididos) * 100, 1) if decididos else None,
        "metros_por_mes": [{"mes": m, "metros": round(v, 2)} for m, v in por_mes.items()],
        "metros_por_sonda": [{"sonda": s, "metros": round(v, 2)} for s, v in
                             sorted(por_sonda.items(), key=lambda i: -i[1])],
        "diamantes": {
            "amostras_volumetricas": len(bulk),
            "volume_escavado_m3": round(sum(a.volume_m3 or 0 for a in bulk), 2),
            "massa_tratada_t": round(sum(p.massa_tratada_t or 0 for p in processamentos), 3),
            "pendentes_lavaria": sum(1 for a in bulk if a.id not in com_processamento),
            "por_alvo": [{"alvo": alvo, "corte_inferior_mm": corte, "amostras": g["amostras"], "pedras": g["pedras"],
                          "ct": round(g["ct"], 3), "massa_tratada_t": round(g["massa_t"], 3),
                          "teor_ct_100t": round(g["ct"] / g["massa_t"] * 100, 2) if g["massa_t"] and corte else None}
                         for (alvo, corte), g in sorted(por_alvo.items(), key=lambda i: (i[0][0], i[0][1] or 0))],
            "distribuicao_peneira": [{"classe": c, "pedras": dtc[c]["pedras"], "ct": round(dtc[c]["ct"], 3)}
                                     for c in dia.CLASSES_DTC if c in dtc],
        },
    }
    if project_id:  # FX-P-04: orçamento e metros planeados vs executados
        projeto = db.get(Project, project_id)
        executados = sum(f.profundidade_final or 0 for f in furos if f.data_fim)
        custo = sum(f.custo_usd or 0 for f in furos)
        saida["plano_execucao"] = {
            "metros_planeados": projeto.metros_planeados if projeto else None,
            "metros_executados": round(executados, 2),
            "metros_pct": round(executados / projeto.metros_planeados * 100, 1)
            if projeto and projeto.metros_planeados else None,
            "orcamento_usd": projeto.orcamento_usd if projeto else None,
            "custo_executado_usd": round(custo, 2),
            "orcamento_pct": round(custo / projeto.orcamento_usd * 100, 1)
            if projeto and projeto.orcamento_usd else None,
        }
    return saida


def _por_categoria(estimativas) -> list[dict]:
    grupos: dict[tuple, dict] = {}
    for e in estimativas:
        if e.estado == "rejeitado":
            continue
        chave = (e.metodologia or "—", e.categoria or "Sem categoria")
        g = grupos.setdefault(chave, {"metodologia": chave[0], "categoria": chave[1], "estimativas": 0,
                                      "tonelagem": 0.0, "quilates": 0.0, "valor_usd": 0.0})
        g["estimativas"] += 1
        g["tonelagem"] += e.tonelagem or 0
        g["quilates"] += e.quilates or 0
        g["valor_usd"] += e.valor_usd_total or 0
    return [{**g, "tonelagem": round(g["tonelagem"], 2), "quilates": round(g["quilates"], 2),
             "valor_usd": round(g["valor_usd"], 2)} for g in grupos.values()]
