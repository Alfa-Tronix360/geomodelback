"""Fase 5 — metodologia, fase e entregáveis do projecto (F5-07 a F5-13, F5-15)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import Contexto, exige, exigir_empresa
from app.models import CatalogItem, Project, agora
from app.schemas import EntregavelActualizar, MetodologiaActualizar, MudarFase
from app.services import metodologias as met
from app.services.auditoria import auditar, serializar

router = APIRouter(prefix="/projects", tags=["Metodologia do projecto"])


def _projecto(db: Session, company_id: str, project_id: str) -> Project:
    projeto = db.get(Project, project_id)
    if projeto is None or projeto.company_id != company_id or projeto.eliminado_em is not None:
        raise HTTPException(404, "Projecto não encontrado")
    return projeto


def _item(i: CatalogItem | None) -> dict | None:
    if i is None:
        return None
    return {"codigo": i.codigo, "nome": i.nome, **(i.atributos or {})}


def _descrever(db: Session, projeto: Project) -> dict:
    cid = projeto.company_id
    fases = met.fases(db, cid, projeto.metodologia)
    actual = next((f for f in fases if f.codigo == projeto.fase_codigo), None)
    if actual is None and projeto.fase_codigo:
        actual = db.scalar(select(CatalogItem).where(CatalogItem.company_id == cid, CatalogItem.tipo == "fase",
                                                     CatalogItem.codigo == projeto.fase_codigo))
    em_falta = met.entregaveis_em_falta(projeto)
    edicoes = [_item(e) for e in met.itens(db, cid, "edicao_codigo")]
    alertas = []
    if projeto.metodologia == "GKZ" and not projeto.grupo_complexidade:
        alertas.append("Metodologia russa: indique o grupo de complexidade do jazigo (I a IV) — F5-09.")
    if projeto.metodologia in met.FAMILIA_JORC or projeto.metodologia_secundaria in met.FAMILIA_JORC:
        if not (projeto.pessoa_competente or {}).get("nome"):
            alertas.append("JORC/SAMREC: indique a Pessoa Competente (nome, organismo e nº de membro) — F5-10.")
        if not projeto.edicao_codigo:
            alertas.append("JORC/SAMREC: indique a edição do código — F5-10.")
    return {
        "metodologia": projeto.metodologia, "metodologia_secundaria": projeto.metodologia_secundaria,
        "grupo_complexidade": projeto.grupo_complexidade, "edicao_codigo": projeto.edicao_codigo,
        "pessoa_competente": projeto.pessoa_competente, "fase_codigo": projeto.fase_codigo,
        "fase": _item(actual), "fases": [_item(f) for f in fases],
        "entregaveis": projeto.entregaveis or [], "em_falta": [e["codigo"] for e in em_falta],
        "pode_avancar": not em_falta,
        "condicionantes": [{"codigo": c.codigo, "nome": c.nome, "unidade": (c.atributos or {}).get("unidade"),
                            "valor": (projeto.condicionantes or {}).get(c.codigo)}
                           for c in met.itens(db, cid, "condicionante")],
        "opcoes": {"metodologias": met.METODOLOGIAS, "grupos": list(met.GRUPOS_COMPLEXIDADE),
                   "edicoes": edicoes},
        "alertas": alertas,
    }


@router.get("/{project_id}/metodologia", summary="Metodologia, fase e entregáveis do projecto")
def obter(project_id: str, ctx: Contexto = Depends(exige("projects", "view")), db: Session = Depends(get_db)):
    return _descrever(db, _projecto(db, exigir_empresa(ctx), project_id))


@router.patch("/{project_id}/metodologia", summary="Configurar a metodologia do projecto (F5-07 a F5-10, F5-15)")
def actualizar(project_id: str, dados: MetodologiaActualizar, ctx: Contexto = Depends(exige("projects", "edit")),
               db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    alteracoes = dados.model_dump(exclude_unset=True)
    try:
        for campo in ("metodologia", "metodologia_secundaria"):
            if campo in alteracoes:
                alteracoes[campo] = met.validar_metodologia(alteracoes[campo], campo)
        if "pessoa_competente" in alteracoes:
            alteracoes["pessoa_competente"] = met.validar_pessoa_competente(alteracoes["pessoa_competente"])
        if "condicionantes" in alteracoes:
            alteracoes["condicionantes"] = met.validar_condicionantes(db, company_id, alteracoes["condicionantes"])
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from None
    principal = alteracoes.get("metodologia", projeto.metodologia)
    secundaria = alteracoes.get("metodologia_secundaria", projeto.metodologia_secundaria)
    if secundaria and secundaria == principal:
        raise HTTPException(422, "A metodologia secundária tem de ser diferente da principal")
    if secundaria and not principal:
        raise HTTPException(422, "Indique primeiro a metodologia principal")
    grupo = alteracoes.get("grupo_complexidade")
    if grupo not in (None, "") and grupo not in met.GRUPOS_COMPLEXIDADE:
        raise HTTPException(422, "Grupo de complexidade: I, II, III ou IV")
    if "grupo_complexidade" in alteracoes:
        alteracoes["grupo_complexidade"] = grupo or None
    if alteracoes.get("edicao_codigo"):
        edicao = db.scalar(select(CatalogItem).where(CatalogItem.company_id == company_id,
                                                     CatalogItem.tipo == "edicao_codigo",
                                                     CatalogItem.codigo == alteracoes["edicao_codigo"]))
        if edicao is None:
            raise HTTPException(422, "Edição do código desconhecida: escolha uma do catálogo (F2-13)")
        normas = {principal, secundaria}
        if (edicao.atributos or {}).get("norma") not in normas:
            raise HTTPException(422, f"A edição {edicao.nome} não é de {' nem '.join(n for n in normas if n) or 'nenhuma norma'}")
    elif "edicao_codigo" in alteracoes:
        alteracoes["edicao_codigo"] = None
    antes = serializar(projeto)
    for campo, valor in alteracoes.items():
        setattr(projeto, campo, valor)
    # a fase actual tem de pertencer à metodologia escolhida
    if "metodologia" in alteracoes and projeto.fase_codigo and \
            projeto.fase_codigo not in {f.codigo for f in met.fases(db, company_id, projeto.metodologia)}:
        projeto.fase_codigo = None
        projeto.entregaveis = None
    auditar(db, ctx, "actualizar", "project", projeto.id, antes=antes, depois=serializar(projeto))
    db.commit()
    return _descrever(db, projeto)


@router.post("/{project_id}/fase", summary="Passar o projecto para outra fase (F5-12)")
def mudar_fase(project_id: str, dados: MudarFase, ctx: Contexto = Depends(exige("projects", "edit")),
               db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = _projecto(db, company_id, project_id)
    if not projeto.metodologia:
        raise HTTPException(422, "Escolha primeiro a metodologia do projecto (F5-07)")
    fases = met.fases(db, company_id, projeto.metodologia)
    codigos = [f.codigo for f in fases]
    if dados.fase_codigo not in codigos:
        raise HTTPException(422, f"Fase desconhecida para {projeto.metodologia}: use {', '.join(codigos)}")
    if dados.fase_codigo == projeto.fase_codigo:
        raise HTTPException(422, "O projecto já está nesta fase")
    em_falta = met.entregaveis_em_falta(projeto)
    avanca = projeto.fase_codigo is None or codigos.index(dados.fase_codigo) > (
        codigos.index(projeto.fase_codigo) if projeto.fase_codigo in codigos else -1)
    if em_falta and avanca:
        raise HTTPException(422, "O projecto só passa de fase com os entregáveis fechados ou justificados. "
                                 "Em falta: " + "; ".join(e["nome"] for e in em_falta))
    if not avanca and not (dados.justificacao or "").strip():
        raise HTTPException(422, "Para voltar a uma fase anterior escreva a justificação")
    antes = serializar(projeto)
    historico = [e for e in (projeto.entregaveis or [])]
    projeto.fase_codigo = dados.fase_codigo
    projeto.entregaveis = met.entregaveis_da_fase(db, company_id, dados.fase_codigo)
    auditar(db, ctx, "actualizar", "project", projeto.id, antes=antes,
            depois=serializar(projeto) | {"entregaveis_fase_anterior": historico,
                                          "justificacao_fase": dados.justificacao})
    db.commit()
    return _descrever(db, projeto)


@router.patch("/{project_id}/entregaveis/{codigo}", summary="Fechar ou justificar um entregável (F5-11)")
def actualizar_entregavel(project_id: str, codigo: str, dados: EntregavelActualizar,
                          ctx: Contexto = Depends(exige("projects", "edit")), db: Session = Depends(get_db)):
    projeto = _projecto(db, exigir_empresa(ctx), project_id)
    lista = [dict(e) for e in (projeto.entregaveis or [])]
    alvo = next((e for e in lista if e["codigo"] == codigo), None)
    if alvo is None:
        raise HTTPException(404, "Entregável não encontrado na fase actual")
    justificacao = (dados.justificacao or "").strip() or None
    if dados.estado == "justificado" and not justificacao:
        raise HTTPException(422, "Escreva a justificação para dar o entregável como justificado")
    antes = dict(alvo)
    alvo.update({"estado": dados.estado, "justificacao": justificacao,
                 "por": ctx.utilizador.nome if dados.estado != "pendente" else None,
                 "em": agora().isoformat(timespec="seconds") if dados.estado != "pendente" else None})
    projeto.entregaveis = lista
    auditar(db, ctx, "actualizar", "project", projeto.id, antes={"entregavel": antes},
            depois={"entregavel": alvo, "codigo": projeto.codigo})
    db.commit()
    return _descrever(db, projeto)
