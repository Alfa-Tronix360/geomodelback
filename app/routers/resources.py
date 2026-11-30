"""Estimativas de recursos: cálculo de tonelagem e metal contido, classificação (Fase 5) e Table 1."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common import paginar
from app.database import get_db
from app.deps import Contexto, exige, exigir_empresa
from app.models import CatalogItem, GeologicalModel, Project, ResourceEstimate, Target, agora
from app.schemas import (
    EstimativaActualizar, EstimativaCriar, EstimativaSaida, Pagina, Table1Guardar,
)
from app.services import metodologias as met
from app.services import recursos as calc
from app.services import table1 as t1
from app.services.auditoria import auditar, serializar
from app.services.geo import calcular_estimativa, validar_densidade, validar_unidade_teor
from app.services.indicadores import indicadores

router = APIRouter(prefix="/resources", tags=["Estimativa de recursos"])


def _obter(db: Session, company_id: str, estimate_id: str) -> ResourceEstimate:
    estimativa = db.get(ResourceEstimate, estimate_id)
    if estimativa is None or estimativa.company_id != company_id:
        raise HTTPException(404, "Estimativa de recursos não encontrada")
    return estimativa


def _validar_projecto(db: Session, company_id: str, project_id: str) -> Project:
    projeto = db.get(Project, project_id)
    if projeto is None or projeto.company_id != company_id or projeto.eliminado_em is not None:
        raise HTTPException(422, "O projecto indicado não existe na empresa")
    return projeto


UNIDADES_DIAMANTE = ("ct/100t", "ct/100 t", "ct/t")


def _unidade_projecto(projeto: Project, unidade: str | None) -> None:
    """F4-J5: em projectos de diamantes as unidades de metal (ppm, g/t, %) não se aplicam."""
    if (projeto.tipo_commodity or "") == "diamante" and (unidade or "").strip().lower() not in UNIDADES_DIAMANTE:
        raise HTTPException(422, "Projecto de diamantes: o teor é em ct/100 t ou ct/t (sem ppm, g/t ou metal contido)")


def _validar_modelo(db: Session, company_id: str, project_id: str,
                    model_id: str | None) -> GeologicalModel | None:
    if not model_id:
        return None
    modelo = db.get(GeologicalModel, model_id)
    if modelo is None or modelo.company_id != company_id or modelo.eliminado_em is not None:
        raise HTTPException(422, "O modelo indicado não existe na empresa")
    if modelo.project_id != project_id:
        raise HTTPException(422, "O modelo não pertence ao projecto indicado")
    return modelo


def _recalcular(valores: dict) -> None:
    """Tonelagem e metal são sempre calculados no servidor (F1-01): metal = tonelagem × teor médio."""
    tonelagem, metal = calcular_estimativa(
        valores.get("volume_m3"), valores.get("densidade"), valores.get("teor_medio"),
        valores.get("unidade_teor") or "ppm",
    )
    if tonelagem is not None:
        valores["tonelagem"] = tonelagem
        # sem teor médio não há metal contido (antes usava-se, por engano, o teor de corte)
        valores["metal_contido"] = metal


CAMPOS_CLASSIFICACAO = ("metodologia", "categoria", "metodologia_secundaria", "categoria_secundaria")


def _classificar(db: Session, ctx: Contexto, projeto: Project, valores: dict, alteracoes: dict,
                 estimativa: ResourceEstimate | None = None) -> None:
    """Fase 5: valida a classificação e regista quem a atribuiu (F5-01, F5-08, F5-10, F5-14, F5-17).

    ``valores`` é o estado final (actual + alterações); ``alteracoes`` recebe os campos normalizados.
    """
    company_id = projeto.company_id
    try:
        for campo in ("metodologia", "metodologia_secundaria"):
            met.validar_metodologia(valores.get(campo), campo)
        # a metodologia vem do projecto quando não é indicada (F5-07/F5-08)
        if valores.get("categoria") and not valores.get("metodologia"):
            valores["metodologia"] = alteracoes["metodologia"] = projeto.metodologia
        if valores.get("categoria_secundaria") and not valores.get("metodologia_secundaria"):
            valores["metodologia_secundaria"] = alteracoes["metodologia_secundaria"] = projeto.metodologia_secundaria
        met.validar_categoria(db, company_id, valores.get("metodologia"), valores.get("categoria"))
        met.validar_categoria(db, company_id, valores.get("metodologia_secundaria"),
                              valores.get("categoria_secundaria"), "categoria secundária")
        if "pessoa_competente" in alteracoes:
            alteracoes["pessoa_competente"] = met.validar_pessoa_competente(alteracoes["pessoa_competente"])
        if "criterios" in alteracoes:
            alteracoes["criterios"] = met.validar_criterios(alteracoes["criterios"])
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    if alteracoes.get("edicao_codigo"):
        existe = db.scalar(select(CatalogItem.id).where(CatalogItem.company_id == company_id,
                                                        CatalogItem.tipo == "edicao_codigo",
                                                        CatalogItem.codigo == alteracoes["edicao_codigo"]))
        if existe is None:
            raise HTTPException(422, "Edição do código desconhecida: escolha uma do catálogo (F2-13)")
    if alteracoes.get("target_id"):
        alvo = db.get(Target, alteracoes["target_id"])
        if alvo is None or alvo.project_id != projeto.id or alvo.eliminado_em is not None:
            raise HTTPException(422, "O alvo indicado não pertence ao projecto")
    # por omissão a pessoa competente e a edição do código vêm do projecto (F5-10)
    if estimativa is None:
        if not valores.get("pessoa_competente") and projeto.pessoa_competente:
            alteracoes["pessoa_competente"] = projeto.pessoa_competente
        if not valores.get("edicao_codigo") and projeto.edicao_codigo:
            alteracoes["edicao_codigo"] = projeto.edicao_codigo
    mudou = [c for c in ("categoria", "categoria_secundaria")
             if valores.get(c) and (estimativa is None or getattr(estimativa, c) != valores.get(c))]
    if not mudou:
        return
    justificacao = (valores.get("classificacao_justificacao") or "").strip()
    if "classificacao_justificacao" not in alteracoes or not justificacao:
        raise HTTPException(422, "Ao atribuir ou mudar a categoria escreva a justificação "
                                 "(a plataforma regista quem atribuiu, quando e porquê — F5-14)")
    # F5-17: sem QA/QC aprovado não há Indicado/Medido (nem C1, B, A)
    if any(valores.get(c) in met.EXIGEM_QAQC for c in mudou):
        estado = met.estado_qaqc(db, company_id, projeto.id, valores.get("target_id"))
        if not estado["aprovado"]:
            raise HTTPException(422, f"Sem QA/QC aprovado ({met.mensagem_qaqc(estado)}): a estimativa não pode "
                                     "passar a Indicado ou Medido (C1, B, A) — F5-17")
    alteracoes["classificacao_por"] = ctx.utilizador.id
    alteracoes["classificacao_em"] = agora()
    alteracoes["classificacao_justificacao"] = justificacao


@router.get("", response_model=Pagina[EstimativaSaida], summary="Listar estimativas")
def listar(project_id: str | None = None, estado: str | None = None,
           commodity: str | None = None, categoria: str | None = None, skip: int = 0, limit: int = 50,
           ctx: Contexto = Depends(exige("resources", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    consulta = select(ResourceEstimate).where(ResourceEstimate.company_id == company_id)
    if project_id:
        consulta = consulta.where(ResourceEstimate.project_id == project_id)
    if estado:
        consulta = consulta.where(ResourceEstimate.estado == estado)
    if commodity:
        consulta = consulta.where(ResourceEstimate.commodity == commodity)
    if categoria:
        consulta = consulta.where(ResourceEstimate.categoria == categoria)
    total, items = paginar(db, consulta.order_by(ResourceEstimate.criado_em.desc()), skip, limit)
    return {"total": total, "items": items}


@router.get("/resumo", summary="Totais de recursos (mesma consulta do Dashboard)")
def resumo(project_id: str | None = None, ctx: Contexto = Depends(exige("resources", "view")),
           db: Session = Depends(get_db)):
    """F1-04: os totais do ecrã Recursos saem da mesma consulta que o Dashboard e o projecto."""
    return indicadores(db, exigir_empresa(ctx), project_id)


@router.post("", response_model=EstimativaSaida, status_code=201, summary="Criar estimativa")
def criar(dados: EstimativaCriar, ctx: Contexto = Depends(exige("resources", "create")),
          db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _validar_projecto(db, company_id, dados.project_id)
    _validar_modelo(db, company_id, dados.project_id, dados.model_id)
    _unidade_projecto(projeto, dados.unidade_teor)
    validar_densidade(dados.densidade)
    validar_unidade_teor(dados.unidade_teor)
    if dados.estado in ("validado", "aprovado") and not ctx.superadmin \
            and ("resources", "validate") not in ctx.permissoes:
        raise HTTPException(403, "Sem permissão para validar estimativas")
    valores = dados.model_dump()
    alteracoes = dict(valores)
    _classificar(db, ctx, projeto, valores, alteracoes)
    valores.update(alteracoes)
    _recalcular(valores)
    estimativa = ResourceEstimate(company_id=company_id, criado_por=ctx.utilizador.id, **valores)
    if dados.estado in ("validado", "aprovado"):
        estimativa.validado_por = ctx.utilizador.id
        estimativa.validado_em = agora()
    db.add(estimativa)
    db.flush()
    auditar(db, ctx, "criar", "resource_estimate", estimativa.id, depois=serializar(estimativa))
    db.commit()
    return estimativa


@router.get("/{estimate_id}", response_model=EstimativaSaida, summary="Consultar estimativa")
def obter(estimate_id: str, ctx: Contexto = Depends(exige("resources", "view")),
          db: Session = Depends(get_db)):
    return _obter(db, exigir_empresa(ctx), estimate_id)


@router.patch("/{estimate_id}", response_model=EstimativaSaida, summary="Actualizar estimativa")
def actualizar(estimate_id: str, dados: EstimativaActualizar,
               ctx: Contexto = Depends(exige("resources", "edit")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    estimativa = _obter(db, company_id, estimate_id)
    alteracoes = dados.model_dump(exclude_unset=True)
    projeto = db.get(Project, estimativa.project_id)
    final = {c: getattr(estimativa, c) for c in (*CAMPOS_CLASSIFICACAO, "target_id", "pessoa_competente",
                                                 "edicao_codigo", "classificacao_justificacao")}
    final.update({k: v for k, v in alteracoes.items() if k in final})
    _classificar(db, ctx, projeto, final, alteracoes, estimativa)
    if "model_id" in alteracoes:
        _validar_modelo(db, company_id, estimativa.project_id, alteracoes["model_id"])
    if "densidade" in alteracoes:
        validar_densidade(alteracoes["densidade"])
    if "unidade_teor" in alteracoes:
        validar_unidade_teor(alteracoes["unidade_teor"])
        _unidade_projecto(db.get(Project, estimativa.project_id), alteracoes["unidade_teor"])
    if alteracoes.get("estado") in ("validado", "aprovado") and not ctx.superadmin \
            and ("resources", "validate") not in ctx.permissoes:
        raise HTTPException(403, "Sem permissão para validar estimativas")
    combinado = {
        "volume_m3": alteracoes.get("volume_m3", estimativa.volume_m3),
        "densidade": alteracoes.get("densidade", estimativa.densidade),
        "teor_medio": alteracoes.get("teor_medio", estimativa.teor_medio),
        "unidade_teor": alteracoes.get("unidade_teor", estimativa.unidade_teor),
    }
    _recalcular(combinado)
    for campo in ("tonelagem", "metal_contido"):
        if campo in combinado:
            alteracoes[campo] = combinado[campo]
    estado = alteracoes.get("estado")
    antes = serializar(estimativa)
    for campo, valor in alteracoes.items():
        setattr(estimativa, campo, valor)
    if estado in ("validado", "aprovado"):
        estimativa.validado_por = ctx.utilizador.id
        estimativa.validado_em = agora()
    elif estado is not None:
        estimativa.validado_por = None
        estimativa.validado_em = None
    auditar(db, ctx, "actualizar", "resource_estimate", estimativa.id, antes=antes,
            depois=serializar(estimativa))
    db.commit()
    return estimativa


# ---------------------------------------------------------------- Fase 5: apoio ao cálculo e classificação
@router.get("/apoio/diamantes", summary="Densidade e teor médio sugeridos a partir das amostras (F5-05)")
def apoio_diamantes(project_id: str, target_id: str | None = None, corte_inferior_mm: float | None = None,
                    ctx: Contexto = Depends(exige("resources", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    _validar_projecto(db, company_id, project_id)
    return calc.sugestao_diamantes(db, company_id, project_id, target_id, corte_inferior_mm)


@router.get("/apoio/categorias", summary="Categorias por metodologia e correspondência sugerida (F5-14)")
def apoio_categorias(metodologia: str | None = None, categoria: str | None = None,
                     para_metodologia: str | None = None,
                     ctx: Contexto = Depends(exige("resources", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    from app.services.catalogos import METODOLOGIAS
    return {
        "metodologias": METODOLOGIAS,
        "categorias": {m: met.categorias(db, company_id, m) for m in METODOLOGIAS},
        "exigem_qaqc": sorted(met.EXIGEM_QAQC),
        "criterios": met.CRITERIOS_JORC,
        "sugestoes": met.sugerir_correspondencia(db, company_id, metodologia, categoria, para_metodologia),
        "nota": "A correspondência é sugerida, nunca automática: a categoria final é atribuída pela Pessoa "
                "Competente (JORC/SAMREC) ou aprovada pela comissão de reservas (GKZ).",
    }


@router.get("/{estimate_id}/classificacao", summary="Alertas de classificação, QA/QC e malha (F5-15 a F5-17)")
def classificacao(estimate_id: str, ctx: Contexto = Depends(exige("resources", "view")),
                  db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    est = _obter(db, company_id, estimate_id)
    projeto = db.get(Project, est.project_id)
    from app.models import User
    quem = db.get(User, est.classificacao_por) if est.classificacao_por else None
    grupo = projeto.grupo_complexidade
    malhas = []
    for metodologia, categoria in ((est.metodologia, est.categoria),
                                   (est.metodologia_secundaria, est.categoria_secundaria)):
        if categoria:
            malhas.append({"metodologia": metodologia, "categoria": categoria,
                           "exigida": met.malha_exigida(db, company_id, metodologia, categoria, grupo)})
    condicionantes = [{"codigo": c.codigo, "nome": c.nome, "unidade": (c.atributos or {}).get("unidade"),
                       "valor": (projeto.condicionantes or {}).get(c.codigo)}
                      for c in met.itens(db, company_id, "condicionante")]
    return {
        "alertas": met.alertas_estimativa(db, est, projeto),
        "qaqc": met.estado_qaqc(db, company_id, est.project_id, est.target_id),
        "malha_real": met.espacamento_real(db, company_id, est.project_id, est.target_id),
        "malhas": malhas, "grupo_complexidade": grupo, "condicionantes": condicionantes,
        "atribuida_por": quem.nome if quem else None,
        "sugestoes": met.sugerir_correspondencia(db, company_id, est.metodologia, est.categoria,
                                                 est.metodologia_secundaria or projeto.metodologia_secundaria),
        "projecto": {"metodologia": projeto.metodologia, "metodologia_secundaria": projeto.metodologia_secundaria,
                     "pessoa_competente": projeto.pessoa_competente, "edicao_codigo": projeto.edicao_codigo},
    }


@router.get("/{estimate_id}/curva", summary="Curva tonelagem-teor (F5-04)")
def curva(estimate_id: str, cortes: str | None = Query(None, description="Teores de corte separados por vírgula"),
          ctx: Contexto = Depends(exige("resources", "view")), db: Session = Depends(get_db)):
    est = _obter(db, exigir_empresa(ctx), estimate_id)
    lista = None
    if cortes:
        try:
            partes = cortes.split(";") if ";" in cortes else cortes.split(",")
            lista = [float(c.strip().replace(",", ".")) for c in partes if c.strip()]
        except ValueError:
            raise HTTPException(422, "Teores de corte inválidos") from None
    return calc.curva_tonelagem_teor(db, est, lista)


@router.get("/{estimate_id}/table1", summary="Checklist Table 1 JORC/SAMREC (F5-18, F5-20)")
def table1(estimate_id: str, norma: str | None = None, ctx: Contexto = Depends(exige("resources", "view")),
           db: Session = Depends(get_db)):
    est = _obter(db, exigir_empresa(ctx), estimate_id)
    try:
        return t1.avaliar(db, est, norma or t1.norma_por_omissao(est))
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None


@router.put("/{estimate_id}/table1", summary="Guardar o estado e os comentários dos critérios (F5-18)")
def guardar_table1(estimate_id: str, dados: Table1Guardar, ctx: Contexto = Depends(exige("resources", "edit")),
                   db: Session = Depends(get_db)):
    est = _obter(db, exigir_empresa(ctx), estimate_id)
    antes = {"table1": est.table1}
    try:
        t1.guardar(est, dados.norma, dados.criterios, ctx.utilizador.id)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    auditar(db, ctx, "actualizar", "resource_estimate", est.id, antes=antes,
            depois={"table1": est.table1, "codigo": est.nome})
    db.commit()
    return t1.avaliar(db, est, dados.norma)


@router.get("/{estimate_id}/table1/exportar", summary="Relatório Table 1 em PDF ou Word (F5-19)")
def exportar_table1(estimate_id: str, norma: str | None = None, formato: str = "pdf",
                    ctx: Contexto = Depends(exige("resources", "view")), db: Session = Depends(get_db)):
    est = _obter(db, exigir_empresa(ctx), estimate_id)
    norma = norma or t1.norma_por_omissao(est)
    try:
        rel = t1.avaliar(db, est, norma)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    nome = "".join(c if c.isalnum() or c in "-_" else "_" for c in est.nome)[:60]
    if formato == "docx":
        conteudo, tipo, ext = t1.exportar_docx(est, rel), \
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
    elif formato == "pdf":
        conteudo, tipo, ext = t1.exportar_pdf(est, rel), "application/pdf", "pdf"
    else:
        raise HTTPException(422, "Formato: pdf ou docx")
    return Response(conteudo, media_type=tipo,
                    headers={"Content-Disposition": f'attachment; filename="Table1_{norma}_{nome}.{ext}"'})


@router.post("/{estimate_id}/validate", response_model=EstimativaSaida,
             summary="Validar estimativa")
def validar(estimate_id: str, ctx: Contexto = Depends(exige("resources", "validate")),
            db: Session = Depends(get_db)):
    estimativa = _obter(db, exigir_empresa(ctx), estimate_id)
    antes = serializar(estimativa)
    estimativa.estado = "validado"
    estimativa.validado_por = ctx.utilizador.id
    estimativa.validado_em = agora()
    auditar(db, ctx, "validar", "resource_estimate", estimativa.id, antes=antes,
            depois=serializar(estimativa))
    db.commit()
    return estimativa


@router.delete("/{estimate_id}", status_code=204, summary="Apagar estimativa")
def eliminar(estimate_id: str, ctx: Contexto = Depends(exige("resources", "delete")),
             db: Session = Depends(get_db)):
    estimativa = _obter(db, exigir_empresa(ctx), estimate_id)
    auditar(db, ctx, "eliminar", "resource_estimate", estimativa.id, antes=serializar(estimativa))
    db.delete(estimativa)
    db.commit()
