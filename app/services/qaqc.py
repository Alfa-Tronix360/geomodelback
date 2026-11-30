"""Controlo QA/QC por lote — Fase 4 (F4-11).

Para cada lote (guia de remessa) junta os resultados das amostras de controlo:

- padrões (CRM): z = (valor − certificado) ÷ desvio; |z| ≤ 2 bom, 2–3 aviso, > 3 falha;
  sem desvio certificado usa-se ±5 % do valor certificado como 1 desvio;
- brancos: falha se o valor for maior do que 5 × LD (sem LD não se avalia);
- duplicados: diferença relativa |a − b| ÷ média; falha acima de 20 %
  (pares abaixo do LD não contam).

O lote fica com a sugestão «aprovar» se não houver falhas; a decisão (aprovado/rejeitado) é de
quem tem a permissão de validar resultados e fica registada.
"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AssayResult, CatalogItem, QaqcBatch, Sample

Z_AVISO, Z_FALHA = 2.0, 3.0
BRANCO_FATOR_LD = 5.0
DUPLICADO_DIF_MAX = 0.20
DESVIO_PADRAO_SEM_CRM = 0.05
SEM_LOTE = "(sem lote)"


def _chave(parametro: str) -> str:
    return parametro.strip().lower()


def analisar(db: Session, company_id: str, project_id: str, lote: str | None = None) -> list[dict]:
    amostras = list(db.scalars(select(Sample).where(
        Sample.company_id == company_id, Sample.project_id == project_id, Sample.eliminado_em.is_(None))))
    por_id = {a.id: a for a in amostras}
    resultados: dict[str, list[AssayResult]] = defaultdict(list)
    if amostras:
        for r in db.scalars(select(AssayResult).where(AssayResult.sample_id.in_(list(por_id)),
                                                      AssayResult.estado != "rejeitado")):
            resultados[r.sample_id].append(r)
    decisoes = {d.lote: d for d in db.scalars(select(QaqcBatch).where(
        QaqcBatch.company_id == company_id, QaqcBatch.project_id == project_id))}

    lotes: dict[str, dict] = {}
    for a in amostras:
        nome = a.lote or SEM_LOTE
        if lote and nome != lote:
            continue
        item = lotes.setdefault(nome, {"lote": nome, "amostras": 0, "padroes": [], "brancos": [], "duplicados": []})
        item["amostras"] += 1
        if a.qaqc_tipo == "padrao":
            crm = db.get(CatalogItem, a.crm_id) if a.crm_id else None
            certificados = {_chave(v["parametro"]): v for v in ((crm.atributos or {}).get("valores") or [])} if crm else {}
            for r in resultados[a.id]:
                cert = certificados.get(_chave(r.parametro))
                if cert is None or str(cert.get("unidade", "")).lower() != r.unidade.lower():
                    continue
                desvio = cert.get("desvio") or cert["valor"] * DESVIO_PADRAO_SEM_CRM
                z = (r.valor - cert["valor"]) / desvio if desvio else 0.0
                estado = "falha" if abs(z) > Z_FALHA else "aviso" if abs(z) > Z_AVISO else "bom"
                item["padroes"].append({
                    "amostra": a.codigo, "crm": crm.codigo, "parametro": r.parametro, "unidade": r.unidade,
                    "valor": r.valor, "certificado": cert["valor"], "desvio": desvio, "z": round(z, 2),
                    "data": (r.data_resultado or r.criado_em.date()).isoformat(), "estado": estado})
        elif a.qaqc_tipo == "branco":
            for r in resultados[a.id]:
                ld = r.limite_deteccao
                if ld:
                    estado = "falha" if r.valor > BRANCO_FATOR_LD * ld and not r.abaixo_ld else "bom"
                else:
                    estado = "sem LD"
                item["brancos"].append({"amostra": a.codigo, "parametro": r.parametro, "unidade": r.unidade,
                                        "valor": r.valor, "abaixo_ld": r.abaixo_ld, "limite_deteccao": ld, "estado": estado})
        elif a.qaqc_tipo == "duplicado" and a.amostra_original_id in por_id:
            originais = {(_chave(r.parametro), r.unidade.lower()): r for r in resultados[a.amostra_original_id]}
            for r in resultados[a.id]:
                o = originais.get((_chave(r.parametro), r.unidade.lower()))
                if o is None:
                    continue
                if o.abaixo_ld and r.abaixo_ld:
                    continue
                media = (o.valor + r.valor) / 2
                dif = abs(o.valor - r.valor) / media if media else 0.0
                item["duplicados"].append({
                    "original": por_id[a.amostra_original_id].codigo, "duplicado": a.codigo, "parametro": r.parametro,
                    "unidade": r.unidade, "valor_original": o.valor, "valor_duplicado": r.valor,
                    "diferenca_relativa_pct": round(dif * 100, 1),
                    "estado": "falha" if dif > DUPLICADO_DIF_MAX else "bom"})

    saida = []
    for nome, item in sorted(lotes.items()):
        controlos = item["padroes"] + item["brancos"] + item["duplicados"]
        falhas = sum(1 for c in controlos if c["estado"] == "falha")
        avisos = sum(1 for c in controlos if c["estado"] in ("aviso", "sem LD"))
        decisao = decisoes.get(nome)
        saida.append({
            **item,
            "controlos": len(controlos), "falhas": falhas, "avisos": avisos,
            "sugestao": "sem controlos" if not controlos else ("rejeitar" if falhas else "aprovar"),
            "estado": decisao.estado if decisao else "pendente",
            "comentario": decisao.comentario if decisao else None,
            "decidido_por": decisao.decidido_por if decisao else None,
            "decidido_em": decisao.decidido_em.isoformat() if decisao and decisao.decidido_em else None,
        })
    return saida


def estado_lote(db: Session, company_id: str, project_id: str, lote: str | None) -> str:
    """Estado QA/QC do lote de uma amostra (usado mais tarde: F5-17 — sem QA/QC aprovado não há Indicado/Medido)."""
    decisao = db.scalar(select(QaqcBatch).where(QaqcBatch.company_id == company_id, QaqcBatch.project_id == project_id,
                                               QaqcBatch.lote == (lote or SEM_LOTE)))
    return decisao.estado if decisao else "pendente"
