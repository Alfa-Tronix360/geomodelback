"""Menu Relatórios / Exportação — Fase 6 (F6-01 a F6-09)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import Contexto, exige, exigir_empresa
from app.models import DrillHole, Project, ResourceEstimate
from app.services import relatorios as rel
from app.services.auditoria import auditar
from app.services.documentos import Documento, gerar, nome_ficheiro

router = APIRouter(prefix="/reports", tags=["Relatórios e exportação"])

TIPO_CSV = "text/csv; charset=utf-8"


def _projecto(db: Session, company_id: str, project_id: str) -> Project:
    projeto = db.get(Project, project_id)
    if projeto is None or projeto.company_id != company_id or projeto.eliminado_em is not None:
        raise HTTPException(404, "Projecto não encontrado")
    return projeto


def _ficheiro(conteudo: bytes | str, tipo: str, nome: str) -> Response:
    if isinstance(conteudo, str):
        conteudo = ("﻿" + conteudo).encode("utf-8")  # BOM: o Excel abre os acentos correctamente
    return Response(conteudo, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nome}"'})


def _documento(doc: Documento, formato: str, nome: str) -> Response:
    try:
        conteudo, tipo, ext = gerar(doc, formato)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    return _ficheiro(conteudo, tipo, f"{nome_ficheiro(nome)}.{ext}")


# ---------------------------------------------------------------- F6-01 / F6-05 exportação para modelação
@router.get("/projects/{project_id}/modelacao.zip",
            summary="Collar, survey, assay, lithology (e diamantes) num ZIP (F6-01, F6-05)")
def modelacao_zip(project_id: str, abaixo_ld: str = "metade", ctx: Contexto = Depends(exige("drill_holes", "export")),
                  db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    try:
        conteudo = rel.exportar_modelacao_zip(db, company_id, projeto.id, nome_ficheiro(projeto.codigo), abaixo_ld)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    auditar(db, ctx, "exportar", "project", projeto.id, depois={"codigo": projeto.codigo, "exportacao": "modelacao"})
    db.commit()
    return _ficheiro(conteudo, "application/zip", f"{nome_ficheiro(projeto.codigo)}_modelacao.zip")


@router.get("/projects/{project_id}/modelacao/{tabela}",
            summary="Uma tabela para os softwares de modelação: collar, survey, assay, lithology ou diamantes")
def modelacao(project_id: str, tabela: str, abaixo_ld: str = "metade",
              ctx: Contexto = Depends(exige("drill_holes", "export")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    tabela = tabela.removesuffix(".csv")
    try:
        texto = rel.exportar_modelacao(db, company_id, projeto.id, tabela, abaixo_ld)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    auditar(db, ctx, "exportar", "project", projeto.id, depois={"codigo": projeto.codigo, "exportacao": tabela})
    db.commit()
    return _ficheiro(texto, TIPO_CSV, f"{nome_ficheiro(projeto.codigo)}_{tabela}.csv")


# ---------------------------------------------------------------- F6-02 relatório mensal de sondagens
@router.get("/sondagens-mensal", summary="Relatório mensal de sondagens: metros, furos, custos (F6-02)")
def sondagens_mensal(ano: int | None = None, mes: int | None = None, project_id: str | None = None,
                     formato: str = "json", ctx: Contexto = Depends(exige("drill_holes", "view")),
                     db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    hoje = date.today()
    ano, mes = ano or hoje.year, mes or hoje.month
    if project_id:
        _projecto(db, company_id, project_id)
    try:
        dados = rel.mensal_sondagens(db, company_id, ano, mes, project_id)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    nome = f"sondagens_{ano}-{mes:02d}"
    if formato == "json":
        return dados
    if formato == "csv":
        return _ficheiro(rel.mensal_sondagens_csv(dados), TIPO_CSV, f"{nome}.csv")
    return _documento(rel.mensal_sondagens_documento(dados, ctx.empresa.nome if ctx.empresa else None), formato, nome)


# ---------------------------------------------------------------- F6-03 QA/QC por lote
@router.get("/projects/{project_id}/qaqc", summary="Relatório QA/QC de um lote (F6-03)")
def qaqc_lote(project_id: str, lote: str, formato: str = "pdf", ctx: Contexto = Depends(exige("assays", "view")),
              db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    try:
        doc = rel.qaqc_lote_documento(db, company_id, projeto, lote)
    except ValueError as erro:
        raise HTTPException(404, str(erro)) from None
    return _documento(doc, formato, f"QAQC_{projeto.codigo}_{lote}")


# ---------------------------------------------------------------- F6-04 ficha do furo
@router.get("/drill-holes/{hole_id}/ficha", summary="Ficha do furo: log litológico e resultados (F6-04)")
def ficha_furo(hole_id: str, formato: str = "pdf", ctx: Contexto = Depends(exige("drill_holes", "view")),
               db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    furo = db.get(DrillHole, hole_id)
    if furo is None or furo.company_id != company_id or furo.eliminado_em is not None:
        raise HTTPException(404, "Furo de sondagem não encontrado")
    return _documento(rel.ficha_furo_documento(db, furo), formato, f"Ficha_{furo.codigo}")


# ---------------------------------------------------------------- F6-06 a F6-08 relatórios por metodologia
@router.get("/projects/{project_id}/dupla-apresentacao",
            summary="Quadro de recursos GKZ e JORC/SAMREC lado a lado (F6-06)")
def dupla_apresentacao(project_id: str, formato: str = "json", ctx: Contexto = Depends(exige("resources", "view")),
                       db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    dados = rel.dupla_apresentacao(db, company_id, projeto)
    if formato == "json":
        return dados
    return _documento(rel.dupla_apresentacao_documento(dados, projeto), formato, f"Recursos_{projeto.codigo}")


@router.get("/projects/{project_id}/reservas-gkz",
            summary="Relatório russo de cálculo de reservas: blocos, categorias e condicionantes (F6-07)")
def reservas_gkz(project_id: str, formato: str = "pdf", ctx: Contexto = Depends(exige("resources", "view")),
                 db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    try:
        doc = rel.reservas_gkz_documento(db, company_id, projeto)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    return _documento(doc, formato, f"Reservas_GKZ_{projeto.codigo}")


@router.get("/resources/{estimate_id}/declaracao",
            summary="Declaração de recursos JORC/SAMREC com a Pessoa Competente e a Table 1 anexa (F6-08)")
def declaracao(estimate_id: str, norma: str | None = None, formato: str = "pdf",
               ctx: Contexto = Depends(exige("resources", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    est = db.get(ResourceEstimate, estimate_id)
    if est is None or est.company_id != company_id:
        raise HTTPException(404, "Estimativa não encontrada")
    projeto = _projecto(db, company_id, est.project_id)
    try:
        doc = rel.declaracao_documento(db, company_id, projeto, est, norma)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    return _documento(doc, formato, f"Declaracao_{norma or 'JORC'}_{est.nome}")
