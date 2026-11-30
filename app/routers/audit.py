"""Consulta e exportação do registo de auditoria."""
import csv
import io
from datetime import date, datetime

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common import paginar
from app.database import get_db
from app.deps import Contexto, exige
from app.models import AuditLog, DrillHole, Sample, User
from app.schemas import AuditoriaSaida, Pagina

router = APIRouter(prefix="/audit", tags=["Auditoria"])


def _consulta(ctx: Contexto, company_id: str | None, accao: str | None, entidade: str | None,
              user_id: str | None, desde: date | None, ate: date | None):
    consulta = select(AuditLog)
    if ctx.company_id:
        consulta = consulta.where(AuditLog.company_id == ctx.company_id)
    elif company_id:
        consulta = consulta.where(AuditLog.company_id == company_id)
    if accao:
        consulta = consulta.where(AuditLog.accao == accao)
    if entidade:
        consulta = consulta.where(AuditLog.entidade == entidade)
    if user_id:
        consulta = consulta.where(AuditLog.user_id == user_id)
    if desde:
        consulta = consulta.where(AuditLog.criado_em >= datetime.combine(desde, datetime.min.time()))
    if ate:
        consulta = consulta.where(AuditLog.criado_em <= datetime.combine(ate, datetime.max.time()))
    return consulta


def _rotulo(dados: dict | None) -> str | None:
    if not dados:
        return None
    for campo in ("codigo", "nome", "email", "slug"):
        valor = dados.get(campo)
        if valor:
            return str(valor)
    return None


def _enriquecer(db: Session, registos: list[AuditLog]) -> list[AuditoriaSaida]:
    """F1-11: em vez de UUIDs, mostra o nome do utilizador e o código da entidade (ex.: FUR-001)."""
    user_ids = {r.user_id for r in registos if r.user_id}
    utilizadores = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    furo_ids, amostra_ids = set(), set()
    for r in registos:
        dados = r.dados_depois or r.dados_antes or {}
        if dados.get("drill_hole_id"):
            furo_ids.add(dados["drill_hole_id"])
        if dados.get("sample_id"):
            amostra_ids.add(dados["sample_id"])
    furos = {f.id: f.codigo for f in db.scalars(select(DrillHole).where(DrillHole.id.in_(furo_ids)))} \
        if furo_ids else {}
    amostras = {a.id: a.codigo for a in db.scalars(select(Sample).where(Sample.id.in_(amostra_ids)))} \
        if amostra_ids else {}

    saida = []
    for r in registos:
        dados = r.dados_depois or r.dados_antes or {}
        codigo = _rotulo(dados)
        if r.entidade == "assay_result":
            amostra = amostras.get(dados.get("sample_id"))
            parametro = dados.get("parametro")
            codigo = " · ".join(p for p in (amostra, parametro) if p) or codigo
        elif r.entidade in ("drill_survey", "drill_interval"):
            furo = furos.get(dados.get("drill_hole_id"))
            troco = f"{dados.get('de')}–{dados.get('ate')} m" if "de" in dados else (
                f"{dados.get('profundidade')} m" if "profundidade" in dados else None)
            codigo = " · ".join(str(p) for p in (furo, troco) if p) or codigo
        elif codigo is None and r.entidade == "user" and r.entidade_id in utilizadores:
            codigo = utilizadores[r.entidade_id].nome
        utilizador = utilizadores.get(r.user_id)
        item = AuditoriaSaida.model_validate(r)
        item.user_nome = utilizador.nome if utilizador else None
        item.user_email = utilizador.email if utilizador else None
        item.entidade_codigo = codigo
        saida.append(item)
    return saida


@router.get("", response_model=Pagina[AuditoriaSaida], summary="Consultar auditoria")
def listar(accao: str | None = None, entidade: str | None = None, user_id: str | None = None,
           company_id: str | None = None, desde: date | None = None, ate: date | None = None,
           skip: int = 0, limit: int = 100,
           ctx: Contexto = Depends(exige("audit", "view")), db: Session = Depends(get_db)):
    consulta = _consulta(ctx, company_id, accao, entidade, user_id, desde, ate)
    total, items = paginar(db, consulta.order_by(AuditLog.criado_em.desc()), skip, limit)
    return {"total": total, "items": _enriquecer(db, list(items))}


@router.get("/export", summary="Exportar auditoria em CSV")
def exportar(accao: str | None = None, entidade: str | None = None, user_id: str | None = None,
             company_id: str | None = None, desde: date | None = None, ate: date | None = None,
             ctx: Contexto = Depends(exige("audit", "export")), db: Session = Depends(get_db)):
    consulta = _consulta(ctx, company_id, accao, entidade, user_id, desde, ate)
    registos = _enriquecer(db, list(db.scalars(consulta.order_by(AuditLog.criado_em.desc()).limit(50_000))))
    buffer = io.StringIO()
    escritor = csv.writer(buffer, delimiter=";")
    escritor.writerow(["criado_em", "utilizador", "email", "accao", "entidade", "codigo", "ip",
                       "id", "company_id", "user_id", "entidade_id", "dados_antes", "dados_depois"])
    for registo in registos:
        escritor.writerow([
            registo.criado_em.isoformat() if registo.criado_em else "", registo.user_nome or "",
            registo.user_email or "", registo.accao, registo.entidade, registo.entidade_codigo or "",
            registo.ip or "", registo.id, registo.company_id, registo.user_id, registo.entidade_id,
            registo.dados_antes, registo.dados_depois,
        ])
    conteudo = buffer.getvalue().encode("utf-8-sig")
    return StreamingResponse(
        io.BytesIO(conteudo), media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=auditoria.csv"},
    )
