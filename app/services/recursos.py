"""Fase 5 — cálculos de apoio às estimativas: curva tonelagem-teor (F5-04) e sugestão de densidade e
teor médio a partir das amostras em projectos de diamantes (F5-05)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AssayResult, CatalogItem, DiamondResult, ResourceEstimate, Sample
from app.services import diamantes
from app.services.geo import calcular_estimativa

# conversão para ppm (para comparar resultados de laboratório com a unidade da estimativa)
_PARA_PPM = {"ppm": 1.0, "g/t": 1.0, "%": 10_000.0, "ppb": 0.001, "kg/t": 1_000.0}


def _amostras(db: Session, company_id: str, project_id: str, target_id: str | None) -> list[Sample]:
    consulta = select(Sample).where(Sample.company_id == company_id, Sample.project_id == project_id,
                                    Sample.eliminado_em.is_(None), Sample.qaqc_tipo == "normal")
    if target_id:
        consulta = consulta.where(Sample.target_id == target_id)
    return list(db.scalars(consulta))


def sugestao_diamantes(db: Session, company_id: str, project_id: str, target_id: str | None = None,
                       corte_inferior_mm: float | None = None) -> dict:
    """F5-05: densidade = média das amostras do domínio; teor médio = ponderado pela massa tratada,
    só com resultados do mesmo corte inferior (F4-J2)."""
    amostras = _amostras(db, company_id, project_id, target_id)
    densidades = [a.densidade_aparente for a in amostras if a.densidade_aparente]
    por_corte: dict[float, dict] = {}
    ids = [a.id for a in amostras]
    if ids:
        for r in db.scalars(select(DiamondResult).where(DiamondResult.sample_id.in_(ids))):
            t = diamantes.teores(db, r)
            corte, massa = t["corte_inferior_mm"], t["massa_tratada_t"]
            if not (corte and massa):
                continue
            g = por_corte.setdefault(corte, {"ct": 0.0, "massa_t": 0.0, "amostras": 0})
            g["ct"] += r.peso_total_ct
            g["massa_t"] += massa
            g["amostras"] += 1
    cortes = [{"corte_inferior_mm": c, "amostras": g["amostras"], "massa_t": round(g["massa_t"], 3),
               "teor_medio_ct_100t": round(g["ct"] / g["massa_t"] * 100, 3)} for c, g in sorted(por_corte.items())]
    avisos = []
    escolhido = None
    if corte_inferior_mm is not None:
        escolhido = next((c for c in cortes if abs(c["corte_inferior_mm"] - corte_inferior_mm) < 1e-9), None)
        if escolhido is None and cortes:
            avisos.append(f"Não há resultados com corte inferior de {corte_inferior_mm:g} mm.")
    elif len(cortes) == 1:
        escolhido = cortes[0]
    elif len(cortes) > 1:
        avisos.append("Há resultados com cortes inferiores diferentes: escolha o corte (F4-J2).")
    densidade = round(sum(densidades) / len(densidades), 3) if densidades else None
    if densidade is not None and not 1.8 <= densidade <= 3.2:
        avisos.append(f"Densidade média {densidade:g} t/m³ fora de 1,8–3,2 t/m³ (F4-J4).")
    if not densidades:
        avisos.append("Sem amostras com volume e massa seca para calcular a densidade.")
    return {"densidade": densidade, "amostras_densidade": len(densidades), "cortes": cortes,
            "corte_inferior_mm": escolhido["corte_inferior_mm"] if escolhido else corte_inferior_mm,
            "teor_medio_ct_100t": escolhido["teor_medio_ct_100t"] if escolhido else None, "avisos": avisos}


def _parametro(db: Session, est: ResourceEstimate) -> set[str]:
    """Nomes aceites para o elemento da estimativa (commodity, nome ou símbolo do catálogo)."""
    nomes = {est.commodity.strip().lower()}
    for item in db.scalars(select(CatalogItem).where(CatalogItem.company_id == est.company_id,
                                                     CatalogItem.tipo == "mineral")):
        chaves = {item.nome.lower(), item.codigo.lower(), str((item.atributos or {}).get("simbolo") or "").lower()}
        if nomes & chaves:
            nomes |= {c for c in chaves if c}
    return nomes


def _pontos(db: Session, est: ResourceEstimate) -> tuple[list[tuple[float, float]], str]:
    """(teor na unidade da estimativa, peso). Diamantes: ct/100 t ponderado pela massa tratada."""
    amostras = _amostras(db, est.company_id, est.project_id, est.target_id)
    ids = {a.id: a for a in amostras}
    if not ids:
        return [], "sem amostras"
    if est.unidade_metal == "ct":
        pontos = []
        for r in db.scalars(select(DiamondResult).where(DiamondResult.sample_id.in_(list(ids)))):
            t = diamantes.teores(db, r)
            if t["teor_ct_100t"] is None:
                continue
            if est.corte_inferior_mm and t["corte_inferior_mm"] != est.corte_inferior_mm:
                continue  # F4-J2: só o mesmo corte inferior
            teor = t["teor_ct_100t"] if est.unidade_teor.replace(" ", "") == "ct/100t" else t["teor_ct_t"]
            pontos.append((teor, t["massa_tratada_t"]))
        return pontos, "resultados de diamantes ponderados pela massa tratada"
    unidade = est.unidade_teor.strip().lower()
    if unidade not in _PARA_PPM:
        return [], f"unidade {est.unidade_teor} sem conversão"
    nomes = _parametro(db, est)
    pontos = []
    for r in db.scalars(select(AssayResult).where(AssayResult.sample_id.in_(list(ids)),
                                                  AssayResult.estado != "rejeitado")):
        if r.parametro.strip().lower() not in nomes or r.unidade.strip().lower() not in _PARA_PPM:
            continue
        a = ids[r.sample_id]
        peso = (a.ate - a.de) if a.de is not None and a.ate is not None and a.ate > a.de else 1.0
        valor = r.valor * _PARA_PPM[r.unidade.strip().lower()] / _PARA_PPM[unidade]
        pontos.append((valor, peso))
    return pontos, "resultados de laboratório ponderados pelo comprimento da amostra"


def curva_tonelagem_teor(db: Session, est: ResourceEstimate, cortes: list[float] | None = None) -> dict:
    """F5-04: tabela tonelagem-teor por vários teores de corte.

    A proporção de amostras acima de cada corte é aplicada à tonelagem da estimativa (aproximação por
    amostras; uma curva por blocos vem do software de modelação).
    """
    pontos, fonte = _pontos(db, est)
    aviso = ("Aproximação por amostras: a proporção acima do corte é aplicada à tonelagem da estimativa. "
             "Para uma curva por blocos use o modelo de blocos do software de modelação.")
    if not pontos:
        return {"fonte": fonte, "amostras": 0, "linhas": [], "aviso": aviso, "unidade_teor": est.unidade_teor,
                "unidade_metal": est.unidade_metal}
    total = sum(p for _, p in pontos)
    if not cortes:
        valores = sorted(v for v, _ in pontos)
        maximo = valores[int(len(valores) * 0.9)] if len(valores) > 1 else valores[0]
        passo = maximo / 8 if maximo > 0 else 1
        cortes = [round(passo * i, 6) for i in range(0, 9)]
    linhas = []
    for corte in sorted(set(cortes)):
        acima = [(v, p) for v, p in pontos if v >= corte]
        peso = sum(p for _, p in acima)
        teor = sum(v * p for v, p in acima) / peso if peso else None
        fraccao = peso / total if total else 0
        tonelagem = est.tonelagem * fraccao if est.tonelagem is not None else None
        _, metal = calcular_estimativa(1.0, tonelagem, teor, est.unidade_teor) if tonelagem is not None \
            and teor is not None else (None, None)
        linhas.append({"teor_corte": corte, "proporcao_pct": round(fraccao * 100, 1), "amostras": len(acima),
                       "tonelagem": round(tonelagem, 1) if tonelagem is not None else None,
                       "teor_medio": round(teor, 4) if teor is not None else None,
                       "metal": round(metal, 3) if metal is not None else None})
    return {"fonte": fonte, "amostras": len(pontos), "linhas": linhas, "aviso": aviso,
            "unidade_teor": est.unidade_teor, "unidade_metal": est.unidade_metal}
