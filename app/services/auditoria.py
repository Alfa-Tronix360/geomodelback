"""Auditoria de alterações: quem, quando, o quê e os valores antes/depois."""
from __future__ import annotations

from contextvars import ContextVar
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.deps import Contexto
from app.models import AuditLog


# F1-11: IP do pedido em curso, preenchido por um middleware em app.main
ip_pedido: ContextVar[str | None] = ContextVar("ip_pedido", default=None)


def ip_do_pedido(request) -> str | None:
    """IP real do cliente; atrás de um proxy (Render, Vercel) vem em X-Forwarded-For."""
    encaminhado = request.headers.get("x-forwarded-for")
    if encaminhado:
        return encaminhado.split(",")[0].strip()[:60] or None
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()[:60]
    return request.client.host[:60] if request.client else None


def serializar(obj: Any) -> dict:
    if obj is None:
        return {}
    resultado: dict[str, Any] = {}
    for coluna in obj.__table__.columns:
        valor = getattr(obj, coluna.name)
        if isinstance(valor, (datetime, date)):
            valor = valor.isoformat()
        resultado[coluna.name] = valor
    return resultado


def auditar(
    db: Session,
    ctx: Contexto,
    accao: str,
    entidade: str,
    entidade_id: str | None,
    antes: dict | None = None,
    depois: dict | None = None,
    ip: str | None = None,
) -> None:
    db.add(AuditLog(
        company_id=ctx.company_id,
        user_id=ctx.utilizador.id,
        accao=accao,
        entidade=entidade,
        entidade_id=entidade_id,
        dados_antes=antes,
        dados_depois=depois,
        ip=ip or ip_pedido.get(),
    ))
    # avisa (sino) quem tem de agir no passo seguinte do fluxo
    from app.services.notificacoes import apos_auditoria
    apos_auditoria(db, ctx.company_id, ctx.utilizador.id, accao, entidade, antes, depois)
