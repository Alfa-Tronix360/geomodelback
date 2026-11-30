"""Indicadores do dashboard, calculados a partir dos dados de cada empresa.

F1-04: os números saem de ``app.services.indicadores`` — a mesma consulta usada no detalhe do
projecto e no ecrã Recursos — para que nenhum ecrã contradiga outro.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import Contexto, exige, exigir_empresa
from app.schemas import DashboardSaida
from app.services.indicadores import indicadores as calcular

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardSaida, summary="Indicadores do dashboard")
def indicadores(project_id: str | None = None, ctx: Contexto = Depends(exige("dashboard", "view")),
                db: Session = Depends(get_db)):
    return calcular(db, exigir_empresa(ctx), project_id)
