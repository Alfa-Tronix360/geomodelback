"""Estados automáticos de furos e projectos.

Os estados deixam de ser escolhidos à mão: são deduzidos dos dados registados, sempre que se grava
um furo, um survey, um intervalo, uma amostra ou um projecto (e ao listar projectos, para as datas).

Furo
  - abandonado  → só manual (fica até o utilizador o retirar);
  - concluído   → tem data de fim e essa data já chegou (F1-06: nunca concluído com data futura);
  - planeado    → a data de início ainda não chegou;
  - em sondagem → tem data de início, profundidade final, surveys, intervalos ou amostras;
  - planeado    → nenhum dos anteriores.

Projecto
  - suspenso    → só manual (fica até o utilizador o retirar);
  - encerrado   → a data de fim já chegou;
  - planeado    → a data de início ainda não chegou (F1-06: nunca activo com início futuro);
  - activo      → a data de início já chegou, ou algum furo está em sondagem ou concluído;
  - planeado    → nenhum dos anteriores.

Amostra (F1-05, F4-04, F4-08)
  - rejeitada   → só manual;
  - analisada   → tem pelo menos um resultado laboratorial não rejeitado;
  - recebida    → tem data de recepção ou entrou na lavaria (ou estava analisada e perdeu os resultados);
  - enviada     → tem data de envio;
  - registada   → nenhum dos anteriores (o utilizador pode marcar enviada/recebida à mão).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.models import AssayResult, DrillHole, DrillInterval, DrillSurvey, Project, Sample, Target

MANUAL_FURO = {"abandonado"}
MANUAL_PROJECTO = {"suspenso"}
_CHAVE = "estados_pendentes"


def estado_furo(db: Session, furo: DrillHole, hoje: date | None = None) -> str:
    if furo.estado in MANUAL_FURO:
        return furo.estado
    hoje = hoje or date.today()
    if furo.data_fim is not None and furo.data_fim <= hoje:
        return "concluido"
    if furo.data_inicio is not None and furo.data_inicio > hoje:
        return "planeado"
    if furo.data_inicio is not None or furo.data_fim is not None or furo.profundidade_final is not None:
        return "em_sondagem"
    for modelo in (DrillSurvey, DrillInterval, Sample):
        if db.scalar(select(func.count()).select_from(modelo).where(modelo.drill_hole_id == furo.id)):
            return "em_sondagem"
    return "planeado"


def estado_projecto(db: Session, projecto: Project, hoje: date | None = None) -> str:
    if projecto.estado in MANUAL_PROJECTO:
        return projecto.estado
    hoje = hoje or date.today()
    if projecto.data_fim is not None and projecto.data_fim <= hoje:
        return "encerrado"
    if projecto.data_inicio is not None:
        return "activo" if projecto.data_inicio <= hoje else "planeado"
    em_curso = db.scalar(select(func.count()).select_from(DrillHole).where(
        DrillHole.project_id == projecto.id, DrillHole.eliminado_em.is_(None),
        DrillHole.estado.in_(("em_sondagem", "concluido"))))
    return "activo" if em_curso else "planeado"


MANUAL_AMOSTRA = {"rejeitada"}


def estado_amostra(db: Session, amostra: Sample) -> str:
    if amostra.estado in MANUAL_AMOSTRA:
        return amostra.estado
    from app.models import DiamondResult, IndicatorMineral
    tem_resultado = db.scalar(select(func.count()).select_from(AssayResult).where(
        AssayResult.sample_id == amostra.id, AssayResult.estado != "rejeitado"))
    # Fase 4: resultados de diamantes e de minerais indicadores também contam
    tem_resultado = tem_resultado or db.scalar(select(func.count()).select_from(DiamondResult).where(
        DiamondResult.sample_id == amostra.id)) or db.scalar(select(func.count()).select_from(IndicatorMineral).where(
        IndicatorMineral.sample_id == amostra.id))
    if tem_resultado:
        return "analisada"
    from app.models import PlantProcessing
    entrou_lavaria = db.scalar(select(func.count()).select_from(PlantProcessing).where(
        PlantProcessing.sample_id == amostra.id))
    if amostra.data_recepcao is not None or entrou_lavaria or amostra.estado == "analisada":
        return "recebida"
    if amostra.data_envio is not None and amostra.estado == "registada":
        return "enviada"
    return amostra.estado


def recalcular_amostras(db: Session, amostras: set[str]) -> bool:
    mudou = False
    for sid in amostras:
        amostra = db.get(Sample, sid)
        if amostra is None:
            continue
        novo = estado_amostra(db, amostra)
        if novo != amostra.estado:
            amostra.estado = novo
            mudou = True
    return mudou


def recalcular(db: Session, furos: set[str] = frozenset(), projectos: set[str] = frozenset(),
               amostras: set[str] = frozenset()) -> bool:
    """Recalcula os furos, projectos e amostras indicados (e os projectos dos furos).
    Devolve True se algo mudou."""
    mudou = recalcular_amostras(db, set(amostras))
    projectos = set(projectos)
    for fid in furos:
        furo = db.get(DrillHole, fid)
        if furo is None:
            continue
        projectos.add(furo.project_id)
        novo = estado_furo(db, furo)
        if novo != furo.estado:
            furo.estado = novo
            mudou = True
            if novo == "concluido":
                from app.services.notificacoes import furo_concluido
                furo_concluido(db, furo)
        # Fase 3: um alvo ainda em «anomalia» passa a «testada» quando um furo seu começa
        if furo.target_id and furo.estado in ("em_sondagem", "concluido"):
            alvo = db.get(Target, furo.target_id)
            if alvo is not None and alvo.estado == "anomalia":
                alvo.estado = "testada"
                mudou = True
    if mudou:
        db.flush()  # o estado dos furos conta para o do projecto
    for pid in projectos:
        projecto = db.get(Project, pid)
        if projecto is None:
            continue
        novo = estado_projecto(db, projecto)
        if novo != projecto.estado:
            projecto.estado = novo
            mudou = True
    return mudou


def recalcular_empresa(db: Session, company_id: str | None = None, com_furos: bool = False) -> bool:
    """Para transições que dependem só da data (início/fim a chegar). Usado ao listar projectos e,
    com ``com_furos``, no arranque (acerta os estados escolhidos à mão antes de serem automáticos)."""
    consulta = select(Project.id).where(Project.eliminado_em.is_(None))
    if company_id:
        consulta = consulta.where(Project.company_id == company_id)
    furos: set[str] = set()
    amostras: set[str] = set()
    if com_furos:
        furos = set(db.scalars(select(DrillHole.id).where(DrillHole.eliminado_em.is_(None))))
        # amostras com resultados ou marcadas como analisadas (acerta dados anteriores ao F1-05)
        amostras = set(db.scalars(select(AssayResult.sample_id).distinct()))
        amostras |= set(db.scalars(select(Sample.id).where(Sample.estado == "analisada")))
    return recalcular(db, furos=furos, projectos=set(db.scalars(consulta)), amostras=amostras)


# ---------------------------------------------------------------- ligação automática à sessão
def _pendentes(sessao: Session) -> dict[str, set[str]]:
    return sessao.info.setdefault(_CHAVE, {"furos": set(), "projectos": set(), "amostras": set()})


@event.listens_for(Session, "after_flush")
def _recolher(sessao: Session, _contexto) -> None:
    if sessao.info.get("a_recalcular_estados"):
        return
    pend = _pendentes(sessao)
    for obj in list(sessao.new) + list(sessao.dirty) + list(sessao.deleted):
        if isinstance(obj, DrillHole):
            pend["furos"].add(obj.id)
        elif isinstance(obj, (DrillSurvey, DrillInterval)):
            pend["furos"].add(obj.drill_hole_id)
        elif isinstance(obj, Sample):
            pend["amostras"].add(obj.id)
            if obj.drill_hole_id:
                pend["furos"].add(obj.drill_hole_id)
            pend["projectos"].add(obj.project_id)
        elif isinstance(obj, Project):
            pend["projectos"].add(obj.id)
        elif isinstance(obj, AssayResult):
            pend["amostras"].add(obj.sample_id)
        elif obj.__class__.__name__ in ("PlantProcessing", "DiamondResult", "IndicatorMineral"):
            pend["amostras"].add(obj.sample_id)


@event.listens_for(Session, "before_commit")
def _aplicar(sessao: Session) -> None:
    if sessao.new or sessao.dirty or sessao.deleted:
        sessao.flush()
    pend = sessao.info.pop(_CHAVE, None)
    if not pend or not (pend["furos"] or pend["projectos"] or pend["amostras"]):
        return
    sessao.info["a_recalcular_estados"] = True
    try:
        if recalcular(sessao, pend["furos"], pend["projectos"], pend["amostras"]):
            sessao.flush()
    finally:
        sessao.info.pop("a_recalcular_estados", None)


@event.listens_for(Session, "after_rollback")
def _limpar(sessao: Session) -> None:
    sessao.info.pop(_CHAVE, None)
