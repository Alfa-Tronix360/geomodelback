"""Processamento em lavaria (F4-08) e listas das amostras da Fase 4."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import Contexto, contexto_actual, exige, exigir_empresa
from app.models import CompanyUser, PlantProcessing, Sample, User
from app.services.amostras import DESTINOS, QAQC, TIPOS, TIPOS_BULK, alertas_lavaria
from app.services.auditoria import auditar, serializar

router = APIRouter(tags=["Lavaria e amostras de diamantes"])

METODOS_CONCENTRACAO = {"DMS": "DMS (meio denso)", "jig": "Jig", "raio_x": "Raio-X", "grease": "Grease (mesa de graxa)",
                        "manual": "Manual"}


class ProcessamentoCriar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    data_entrada: date
    data_tratamento: date | None = None
    massa_tratada_t: float | None = Field(None, gt=0, description="Massa tratada (seca), em t")
    corte_inferior_mm: float | None = Field(None, gt=0, description="Bottom cut-off (mm)")
    corte_superior_mm: float | None = Field(None, gt=0, description="Top cut-off (mm)")
    metodo_concentracao: str | None = None
    massa_concentrado_kg: float | None = Field(None, ge=0)
    responsavel_id: str | None = None
    testemunhas: list[str] = Field(default_factory=list, description="Ids dos utilizadores testemunhas")
    notas: str | None = None

    @model_validator(mode="after")
    def _validar(self):
        if self.data_tratamento and self.data_tratamento < self.data_entrada:
            raise ValueError("A data de tratamento não pode ser anterior à de entrada")
        if self.data_entrada > date.today() or (self.data_tratamento and self.data_tratamento > date.today()):
            raise ValueError("As datas da lavaria não podem ser futuras")
        if self.corte_inferior_mm and self.corte_superior_mm and self.corte_superior_mm <= self.corte_inferior_mm:
            raise ValueError("O corte superior tem de ser maior do que o inferior")
        if self.metodo_concentracao and self.metodo_concentracao not in METODOS_CONCENTRACAO:
            raise ValueError(f"Método de concentração inválido: {', '.join(METODOS_CONCENTRACAO)}")
        return self


class ProcessamentoActualizar(ProcessamentoCriar):
    data_entrada: date | None = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def _validar(self):
        return self


class ProcessamentoSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    sample_id: str
    data_entrada: date
    data_tratamento: date | None
    massa_tratada_t: float | None
    corte_inferior_mm: float | None
    corte_superior_mm: float | None
    metodo_concentracao: str | None
    massa_concentrado_kg: float | None
    rendimento_pct: float | None
    responsavel_id: str | None
    testemunhas: list | None
    notas: str | None
    criado_em: datetime
    avisos: list[str] = Field(default_factory=list)


def _amostra(db: Session, company_id: str, sample_id: str) -> Sample:
    amostra = db.get(Sample, sample_id)
    if amostra is None or amostra.company_id != company_id or amostra.eliminado_em is not None:
        raise HTTPException(404, "Amostra não encontrada")
    if amostra.tipo not in TIPOS_BULK:
        raise HTTPException(422, "Só amostras volumétricas e mini-bulk são processadas na lavaria")
    return amostra


def _utilizadores(db: Session, company_id: str, ids: list[str]) -> None:
    for uid in ids:
        if db.get(User, uid) is None or db.scalar(select(CompanyUser).where(
                CompanyUser.company_id == company_id, CompanyUser.user_id == uid)) is None:
            raise HTTPException(422, "Responsável ou testemunha não pertence à empresa")


def _saida(amostra: Sample, p: PlantProcessing) -> ProcessamentoSaida:
    saida = ProcessamentoSaida.model_validate(p)
    seca_t = (amostra.massa_seca_kg or 0) / 1000
    if p.massa_tratada_t and seca_t and p.massa_tratada_t > seca_t * 1.02:
        saida.avisos.append(f"Massa tratada ({p.massa_tratada_t:g} t) maior do que a massa seca da amostra ({seca_t:g} t)")
    if not p.corte_inferior_mm:
        saida.avisos.append("Sem corte inferior: o teor (ct/100 t) não será calculado (F4-J1)")
    return saida


def _validar_combinado(valores: dict) -> None:
    if valores.get("data_tratamento") and valores.get("data_entrada") and valores["data_tratamento"] < valores["data_entrada"]:
        raise HTTPException(422, "A data de tratamento não pode ser anterior à de entrada")
    inf, sup = valores.get("corte_inferior_mm"), valores.get("corte_superior_mm")
    if inf and sup and sup <= inf:
        raise HTTPException(422, "O corte superior tem de ser maior do que o inferior")
    if valores.get("metodo_concentracao") and valores["metodo_concentracao"] not in METODOS_CONCENTRACAO:
        raise HTTPException(422, "Método de concentração inválido")


@router.get("/samples/opcoes/fase4", summary="Listas das amostras (tipos, QA/QC, destinos, métodos)")
def opcoes(ctx: Contexto = Depends(contexto_actual)):
    return {"tipos": TIPOS, "qaqc": QAQC, "destinos": DESTINOS, "metodos_concentracao": METODOS_CONCENTRACAO}


@router.get("/samples/alertas/lavaria", summary="Amostras volumétricas sem processamento há mais de N dias (F4-J3)")
def alertas(project_id: str | None = None, ctx: Contexto = Depends(exige("samples", "view")),
            db: Session = Depends(get_db)):
    return [{"id": a.id, "codigo": a.codigo, "project_id": a.project_id, "avisos": a.avisos}
            for a in alertas_lavaria(db, exigir_empresa(ctx), project_id)]


@router.get("/samples/{sample_id}/processing", response_model=list[ProcessamentoSaida],
            summary="Processamento em lavaria da amostra")
def listar(sample_id: str, ctx: Contexto = Depends(exige("plant", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    amostra = db.get(Sample, sample_id)
    if amostra is None or amostra.company_id != company_id:
        raise HTTPException(404, "Amostra não encontrada")
    return [_saida(amostra, p) for p in db.scalars(select(PlantProcessing).where(
        PlantProcessing.sample_id == sample_id).order_by(PlantProcessing.data_entrada))]


@router.post("/samples/{sample_id}/processing", response_model=ProcessamentoSaida, status_code=201,
             summary="Registar tratamento na lavaria")
def criar(sample_id: str, dados: ProcessamentoCriar, ctx: Contexto = Depends(exige("plant", "create")),
          db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    amostra = _amostra(db, company_id, sample_id)
    _utilizadores(db, company_id, [u for u in [dados.responsavel_id, *dados.testemunhas] if u])
    p = PlantProcessing(company_id=company_id, sample_id=amostra.id, **dados.model_dump())
    db.add(p)
    db.flush()
    auditar(db, ctx, "criar", "plant_processing", p.id, depois=serializar(p) | {"sample_id": amostra.id})
    db.commit()
    return _saida(amostra, p)


@router.patch("/samples/{sample_id}/processing/{processing_id}", response_model=ProcessamentoSaida,
              summary="Actualizar tratamento")
def actualizar(sample_id: str, processing_id: str, dados: ProcessamentoActualizar,
               ctx: Contexto = Depends(exige("plant", "edit")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    amostra = _amostra(db, company_id, sample_id)
    p = db.get(PlantProcessing, processing_id)
    if p is None or p.sample_id != amostra.id:
        raise HTTPException(404, "Tratamento não encontrado")
    alteracoes = dados.model_dump(exclude_unset=True)
    _validar_combinado({c.name: getattr(p, c.name) for c in PlantProcessing.__table__.columns} | alteracoes)
    _utilizadores(db, company_id, [u for u in [alteracoes.get("responsavel_id"), *alteracoes.get("testemunhas", [])] if u])
    antes = serializar(p)
    for campo, valor in alteracoes.items():
        setattr(p, campo, valor)
    auditar(db, ctx, "actualizar", "plant_processing", p.id, antes=antes, depois=serializar(p))
    db.commit()
    return _saida(amostra, p)


@router.delete("/samples/{sample_id}/processing/{processing_id}", status_code=204, summary="Apagar tratamento")
def eliminar(sample_id: str, processing_id: str, ctx: Contexto = Depends(exige("plant", "delete")),
             db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    amostra = _amostra(db, company_id, sample_id)
    p = db.get(PlantProcessing, processing_id)
    if p is None or p.sample_id != amostra.id:
        raise HTTPException(404, "Tratamento não encontrado")
    auditar(db, ctx, "eliminar", "plant_processing", p.id, antes=serializar(p))
    db.delete(p)
    db.commit()
