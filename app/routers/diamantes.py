"""Resultados de diamantes (F4-12), minerais indicadores (F4-14/F4-15) e QA/QC por lote (F4-11)."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import Contexto, contexto_actual, exige, exigir_empresa
from app.models import DiamondResult, IndicatorMineral, PlantProcessing, Project, QaqcBatch, Sample, agora
from app.services import diamantes as svc
from app.services.amostras import TIPOS_BULK
from app.services.auditoria import auditar, serializar
from app.services.qaqc import SEM_LOTE, analisar

router = APIRouter(tags=["Diamantes, minerais indicadores e QA/QC"])


# ---------------------------------------------------------------- esquemas
class Qualidade(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gema_pct: float | None = Field(None, ge=0, le=100)
    quase_gema_pct: float | None = Field(None, ge=0, le=100)
    industrial_pct: float | None = Field(None, ge=0, le=100)
    cor: str | None = None


class DiamanteCriar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sample_id: str
    processing_id: str | None = None
    numero_pedras: int = Field(ge=0)
    peso_total_ct: float = Field(ge=0)
    maior_pedra_ct: float | None = Field(None, ge=0)
    distribuicao: dict[str, dict] | None = Field(None, description='{"+1": {"pedras": 3, "ct": 0.12}, ...}')
    qualidade: Qualidade | None = None
    data_resultado: date | None = None
    notas: str | None = None


class DiamanteActualizar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    processing_id: str | None = None
    numero_pedras: int | None = Field(None, ge=0)
    peso_total_ct: float | None = Field(None, ge=0)
    maior_pedra_ct: float | None = Field(None, ge=0)
    distribuicao: dict[str, dict] | None = None
    qualidade: Qualidade | None = None
    data_resultado: date | None = None
    notas: str | None = None


class DiamanteSaida(BaseModel):
    id: str
    sample_id: str
    amostra_codigo: str
    processing_id: str | None
    numero_pedras: int
    peso_total_ct: float
    maior_pedra_ct: float | None
    distribuicao: dict | None
    qualidade: dict | None
    data_resultado: date | None
    notas: str | None
    corte_inferior_mm: float | None
    massa_tratada_t: float | None
    teor_ct_t: float | None
    teor_ct_100t: float | None
    teor_ct_m3: float | None
    avisos: list[str]
    criado_em: datetime


class IndicadorCriar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sample_id: str
    mineral: str
    fracao_mm: str | None = None
    contagem_graos: int = Field(ge=0)
    massa_kg: float | None = Field(None, gt=0, description="Vazio = massa seca da amostra")
    analises: list[dict] | None = None
    classificacao: str | None = Field(None, max_length=20)
    notas: str | None = None


class IndicadorActualizar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mineral: str | None = None
    fracao_mm: str | None = None
    contagem_graos: int | None = Field(None, ge=0)
    massa_kg: float | None = Field(None, gt=0)
    analises: list[dict] | None = None
    classificacao: str | None = Field(None, max_length=20)
    notas: str | None = None


class DecisaoLote(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: str
    lote: str
    estado: str = Field(pattern="^(aprovado|rejeitado|pendente)$")
    comentario: str | None = None


# ---------------------------------------------------------------- auxiliares
def _amostra(db: Session, company_id: str, sample_id: str) -> Sample:
    amostra = db.get(Sample, sample_id)
    if amostra is None or amostra.company_id != company_id or amostra.eliminado_em is not None:
        raise HTTPException(422, "A amostra indicada não existe na empresa")
    return amostra


def _projecto(db: Session, company_id: str, project_id: str) -> Project:
    projeto = db.get(Project, project_id)
    if projeto is None or projeto.company_id != company_id or projeto.eliminado_em is not None:
        raise HTTPException(404, "Projecto não encontrado")
    return projeto


def _saida_diamante(db: Session, r: DiamondResult) -> DiamanteSaida:
    amostra = db.get(Sample, r.sample_id)
    return DiamanteSaida(
        id=r.id, sample_id=r.sample_id, amostra_codigo=amostra.codigo if amostra else "", processing_id=r.processing_id,
        numero_pedras=r.numero_pedras, peso_total_ct=r.peso_total_ct, maior_pedra_ct=r.maior_pedra_ct,
        distribuicao=r.distribuicao, qualidade=r.qualidade, data_resultado=r.data_resultado, notas=r.notas,
        criado_em=r.criado_em, **svc.teores(db, r))


def _validar_diamante(db: Session, amostra: Sample, valores: dict) -> dict:
    if amostra.tipo not in TIPOS_BULK:
        raise HTTPException(422, "Os resultados de diamantes são de amostras volumétricas ou mini-bulk")
    try:
        valores["distribuicao"] = svc.validar_distribuicao(valores.get("distribuicao"))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if valores.get("maior_pedra_ct") and valores["maior_pedra_ct"] > valores["peso_total_ct"]:
        raise HTTPException(422, "A maior pedra não pode pesar mais do que o total")
    if valores["numero_pedras"] == 0 and valores["peso_total_ct"] > 0:
        raise HTTPException(422, "Há quilates mas o número de pedras é zero")
    if valores.get("processing_id"):
        proc = db.get(PlantProcessing, valores["processing_id"])
        if proc is None or proc.sample_id != amostra.id:
            raise HTTPException(422, "O processamento indicado não é desta amostra")
    q = valores.get("qualidade")
    if q:
        soma = sum(q.get(c) or 0 for c in ("gema_pct", "quase_gema_pct", "industrial_pct"))
        if soma > 100.5:
            raise HTTPException(422, "As percentagens de qualidade somam mais de 100 %")
    return valores


# ---------------------------------------------------------------- opções
@router.get("/diamonds/opcoes", summary="Classes DTC e minerais indicadores")
def opcoes(ctx: Contexto = Depends(contexto_actual)):
    return {"classes_dtc": svc.CLASSES_DTC, "minerais_indicadores": svc.MINERAIS_INDICADORES}


# ---------------------------------------------------------------- F4-12 resultados de diamantes
@router.get("/diamonds", response_model=list[DiamanteSaida], summary="Resultados de diamantes")
def listar_diamantes(project_id: str | None = None, sample_id: str | None = None,
                     ctx: Contexto = Depends(exige("assays", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    consulta = select(DiamondResult).join(Sample, Sample.id == DiamondResult.sample_id).where(
        DiamondResult.company_id == company_id, Sample.eliminado_em.is_(None))
    if project_id:
        consulta = consulta.where(Sample.project_id == project_id)
    if sample_id:
        consulta = consulta.where(DiamondResult.sample_id == sample_id)
    return [_saida_diamante(db, r) for r in db.scalars(consulta.order_by(Sample.codigo))]


@router.post("/diamonds", response_model=DiamanteSaida, status_code=201, summary="Registar resultado de diamantes")
def criar_diamante(dados: DiamanteCriar, ctx: Contexto = Depends(exige("assays", "create")),
                   db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    amostra = _amostra(db, company_id, dados.sample_id)
    valores = _validar_diamante(db, amostra, dados.model_dump(mode="json") | {"data_resultado": dados.data_resultado})
    r = DiamondResult(company_id=company_id, **valores)
    db.add(r)
    db.flush()
    auditar(db, ctx, "criar", "diamond_result", r.id, depois=serializar(r))
    db.commit()
    return _saida_diamante(db, r)


@router.patch("/diamonds/{result_id}", response_model=DiamanteSaida, summary="Actualizar resultado de diamantes")
def actualizar_diamante(result_id: str, dados: DiamanteActualizar, ctx: Contexto = Depends(exige("assays", "edit")),
                        db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    r = db.get(DiamondResult, result_id)
    if r is None or r.company_id != company_id:
        raise HTTPException(404, "Resultado não encontrado")
    alteracoes = dados.model_dump(mode="json", exclude_unset=True)
    if "data_resultado" in alteracoes:
        alteracoes["data_resultado"] = dados.data_resultado
    combinado = {c.name: getattr(r, c.name) for c in DiamondResult.__table__.columns} | alteracoes
    combinado = _validar_diamante(db, db.get(Sample, r.sample_id), combinado)
    if "distribuicao" in alteracoes:
        alteracoes["distribuicao"] = combinado["distribuicao"]
    antes = serializar(r)
    for campo, valor in alteracoes.items():
        setattr(r, campo, valor)
    auditar(db, ctx, "actualizar", "diamond_result", r.id, antes=antes, depois=serializar(r))
    db.commit()
    return _saida_diamante(db, r)


@router.delete("/diamonds/{result_id}", status_code=204, summary="Apagar resultado de diamantes")
def eliminar_diamante(result_id: str, ctx: Contexto = Depends(exige("assays", "delete")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    r = db.get(DiamondResult, result_id)
    if r is None or r.company_id != company_id:
        raise HTTPException(404, "Resultado não encontrado")
    auditar(db, ctx, "eliminar", "diamond_result", r.id, antes=serializar(r))
    db.delete(r)
    db.commit()


@router.get("/projects/{project_id}/diamonds/resumo", summary="Teores por corte inferior e distribuição DTC (F4-J2)")
def resumo(project_id: str, ctx: Contexto = Depends(exige("assays", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    _projecto(db, company_id, project_id)
    return svc.resumo_projecto(db, company_id, project_id)


# ---------------------------------------------------------------- F4-14 / F4-15 minerais indicadores
def _saida_indicador(db: Session, r: IndicatorMineral) -> dict:
    amostra = db.get(Sample, r.sample_id)
    return {**serializar(r), "amostra_codigo": amostra.codigo if amostra else "", **svc.detalhe_indicador(db, r)}


def _validar_indicador(amostra: Sample, valores: dict) -> dict:
    if valores["mineral"] not in svc.MINERAIS_INDICADORES:
        raise HTTPException(422, f"Mineral inválido: {', '.join(svc.MINERAIS_INDICADORES)}")
    if amostra.tipo not in ("minerais_indicadores", "volumetrica", "mini_bulk", "aluviao", "sedimento", "solo"):
        raise HTTPException(422, "Esta amostra não é de minerais indicadores")
    try:
        valores["analises"] = svc.validar_analises(valores.get("analises"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc))
    if valores.get("analises") and len(valores["analises"]) > valores["contagem_graos"]:
        raise HTTPException(422, "Há mais grãos analisados do que grãos contados")
    if not valores.get("fracao_mm"):
        valores["fracao_mm"] = amostra.fracao_mm
    return valores


@router.get("/indicator-minerals", summary="Minerais indicadores")
def listar_indicadores(project_id: str | None = None, sample_id: str | None = None,
                       ctx: Contexto = Depends(exige("assays", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    consulta = select(IndicatorMineral).join(Sample, Sample.id == IndicatorMineral.sample_id).where(
        IndicatorMineral.company_id == company_id, Sample.eliminado_em.is_(None))
    if project_id:
        consulta = consulta.where(Sample.project_id == project_id)
    if sample_id:
        consulta = consulta.where(IndicatorMineral.sample_id == sample_id)
    return [_saida_indicador(db, r) for r in db.scalars(consulta.order_by(Sample.codigo, IndicatorMineral.mineral))]


@router.post("/indicator-minerals", status_code=201, summary="Registar contagem/química de minerais indicadores")
def criar_indicador(dados: IndicadorCriar, ctx: Contexto = Depends(exige("assays", "create")),
                    db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    amostra = _amostra(db, company_id, dados.sample_id)
    r = IndicatorMineral(company_id=company_id, **_validar_indicador(amostra, dados.model_dump()))
    db.add(r)
    db.flush()
    auditar(db, ctx, "criar", "indicator_mineral", r.id, depois=serializar(r))
    db.commit()
    return _saida_indicador(db, r)


@router.patch("/indicator-minerals/{registo_id}", summary="Actualizar minerais indicadores")
def actualizar_indicador(registo_id: str, dados: IndicadorActualizar, ctx: Contexto = Depends(exige("assays", "edit")),
                         db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    r = db.get(IndicatorMineral, registo_id)
    if r is None or r.company_id != company_id:
        raise HTTPException(404, "Registo não encontrado")
    alteracoes = dados.model_dump(exclude_unset=True)
    combinado = _validar_indicador(db.get(Sample, r.sample_id),
                                   {c.name: getattr(r, c.name) for c in IndicatorMineral.__table__.columns} | alteracoes)
    antes = serializar(r)
    for campo in alteracoes:
        setattr(r, campo, combinado[campo])
    auditar(db, ctx, "actualizar", "indicator_mineral", r.id, antes=antes, depois=serializar(r))
    db.commit()
    return _saida_indicador(db, r)


@router.delete("/indicator-minerals/{registo_id}", status_code=204, summary="Apagar minerais indicadores")
def eliminar_indicador(registo_id: str, ctx: Contexto = Depends(exige("assays", "delete")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    r = db.get(IndicatorMineral, registo_id)
    if r is None or r.company_id != company_id:
        raise HTTPException(404, "Registo não encontrado")
    auditar(db, ctx, "eliminar", "indicator_mineral", r.id, antes=serializar(r))
    db.delete(r)
    db.commit()


@router.get("/projects/{project_id}/indicator-minerals/mapa", summary="Abundância por ponto e gráfico Cr2O3–CaO (F4-15)")
def mapa_indicadores(project_id: str, mineral: str | None = None, ctx: Contexto = Depends(exige("assays", "view")),
                     db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    _projecto(db, company_id, project_id)
    pontos: dict[str, dict] = {}
    graos = []
    for r in db.scalars(select(IndicatorMineral).join(Sample, Sample.id == IndicatorMineral.sample_id).where(
            IndicatorMineral.company_id == company_id, Sample.project_id == project_id, Sample.eliminado_em.is_(None))):
        amostra = db.get(Sample, r.sample_id)
        det = svc.detalhe_indicador(db, r)
        if (mineral is None or r.mineral == mineral) and amostra.latitude is not None:
            p = pontos.setdefault(amostra.id, {"amostra": amostra.codigo, "latitude": amostra.latitude,
                                               "longitude": amostra.longitude, "graos": 0, "abundancia_graos_kg": 0.0})
            p["graos"] += r.contagem_graos
            p["abundancia_graos_kg"] = round(p["abundancia_graos_kg"] + (det["abundancia_graos_kg"] or 0), 3)
        if r.mineral == "granada":
            for g in det["analises"]:
                if g.get("cr2o3") is not None and g.get("cao") is not None:
                    graos.append({"amostra": amostra.codigo, "grao": g["grao"], "cr2o3": g["cr2o3"], "cao": g["cao"],
                                  "classificacao": r.classificacao or g["classificacao_auto"]})
    return {"pontos": list(pontos.values()), "granadas": graos,
            "linha_g10": {"descricao": "CaO = 3,375 + 0,25 × Cr2O3 (Cr2O3 ≥ 1 %)", "a": 3.375, "b": 0.25}}


# ---------------------------------------------------------------- F4-11 QA/QC por lote
@router.get("/qaqc", summary="Controlo QA/QC por lote (padrões, brancos e duplicados)")
def qaqc(project_id: str, lote: str | None = None, ctx: Contexto = Depends(exige("assays", "view")),
         db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    _projecto(db, company_id, project_id)
    return analisar(db, company_id, project_id, lote)


@router.post("/qaqc/decisao", summary="Aprovar ou rejeitar um lote")
def decidir(dados: DecisaoLote, ctx: Contexto = Depends(exige("assays", "validate")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    _projecto(db, company_id, dados.project_id)
    lotes = {l["lote"]: l for l in analisar(db, company_id, dados.project_id)}
    if dados.lote not in lotes:
        raise HTTPException(404, "Lote não encontrado no projecto")
    if dados.estado == "aprovado" and lotes[dados.lote]["falhas"] and not (dados.comentario or "").strip():
        raise HTTPException(422, "O lote tem falhas: para o aprovar escreva a justificação no comentário")
    if dados.estado == "aprovado" and not lotes[dados.lote]["controlos"] and not (dados.comentario or "").strip():
        # ex.: lotes de amostras volumétricas (diamantes), cujo controlo não passa por padrões/brancos/duplicados
        raise HTTPException(422, "O lote não tem padrões, brancos nem duplicados: para o aprovar descreva no "
                                 "comentário o controlo feito (F5-17)")
    decisao = db.scalar(select(QaqcBatch).where(QaqcBatch.company_id == company_id,
                                               QaqcBatch.project_id == dados.project_id, QaqcBatch.lote == dados.lote))
    antes = serializar(decisao) if decisao else None
    if decisao is None:
        decisao = QaqcBatch(company_id=company_id, project_id=dados.project_id, lote=dados.lote)
        db.add(decisao)
    decisao.estado = dados.estado
    decisao.comentario = dados.comentario
    decisao.decidido_por = ctx.utilizador.id
    decisao.decidido_em = agora()
    db.flush()
    auditar(db, ctx, "validar" if dados.estado == "aprovado" else "actualizar", "qaqc_batch", decisao.id,
            antes=antes, depois=serializar(decisao) | {"codigo": dados.lote})
    db.commit()
    return {**lotes[dados.lote], "estado": decisao.estado, "comentario": decisao.comentario}


__all__ = ["router", "SEM_LOTE"]
