"""Regras das amostras — Fase 4 (F4-00 a F4-08 e F4-J3/J4).

Quando o mineral principal do projecto é «diamante» (tipo de commodity no catálogo), a plataforma
aceita os tipos próprios (volumétrica, mini-bulk, minerais indicadores) com os campos e as
obrigatoriedades da tabela do §5A.C.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import CatalogItem, DrillHole, Laboratory, PlantProcessing, Project, Sample
from app.services import localizacao

TIPOS = {
    "testemunho": "Testemunho", "rocha": "Rocha", "solo": "Solo", "sedimento": "Sedimento de corrente",
    "aluviao": "Aluvião", "volumetrica": "Volumétrica (bulk)", "mini_bulk": "Mini-bulk",
    "minerais_indicadores": "Minerais indicadores", "outro": "Outro",
}
TIPOS_SUPERFICIE = {"solo", "sedimento", "aluviao", "minerais_indicadores"}  # F4-03
TIPOS_DIAMANTE = {"volumetrica", "mini_bulk", "minerais_indicadores"}  # F4-06
TIPOS_BULK = {"volumetrica", "mini_bulk"}
QAQC = {"normal": "Normal", "duplicado": "Duplicado", "branco": "Branco", "padrao": "Padrão / CRM"}
DESTINOS = {"lavaria_geologica": "Lavaria Geológica", "ct": "CT", "laboratorio_externo": "Laboratório externo"}
ESTADOS_ENVIADA = {"enviada", "recebida", "analisada"}
DENSIDADE_DIAMANTE = (1.8, 3.2)  # F4-J4


def _texto(valor) -> bool:
    return valor is not None and str(valor).strip() != ""


def validar(db: Session, company_id: str, valores: dict, projeto: Project, furo: DrillHole | None,
            amostra_id: str | None = None) -> dict:
    """Confere os valores (já combinados com os actuais, numa actualização). Lança ValueError."""
    tipo = valores.get("tipo") or "testemunho"
    diamante = (projeto.tipo_commodity or "") == "diamante"

    # F4-00 / F4-06: tipos de diamantes só em projectos de diamantes
    if tipo in TIPOS_DIAMANTE and not diamante:
        raise ValueError(f"O tipo «{TIPOS[tipo]}» só existe em projectos de diamantes "
                         "(mineral principal com tipo de commodity «diamante»)")
    # F4-05: testemunho só em furos diamantados
    if tipo == "testemunho" and furo is not None and furo.tipo != "diamantado":
        raise ValueError(f"«Testemunho» só existe em furos diamantados (o furo {furo.codigo} é {furo.tipo})")

    # F4-03: coordenadas obrigatórias nas amostras de superfície
    if tipo in TIPOS_SUPERFICIE:
        localizacao.resolver(db, company_id, valores)
        if valores.get("latitude") is None or valores.get("longitude") is None:
            raise ValueError(f"As amostras de {TIPOS[tipo].lower()} precisam de coordenadas "
                             "(latitude/longitude ou X/Y com o sistema de coordenadas)")
    elif any(valores.get(c) is not None for c in ("latitude", "longitude", "x", "y")):
        localizacao.resolver(db, company_id, valores)

    # F4-01: QA/QC
    qaqc = valores.get("qaqc_tipo") or "normal"
    if qaqc not in QAQC:
        raise ValueError(f"Tipo QA/QC inválido: use {', '.join(QAQC)}")
    if qaqc == "padrao":
        crm = db.get(CatalogItem, valores.get("crm_id")) if valores.get("crm_id") else None
        if crm is None or crm.company_id != company_id or crm.tipo != "crm":
            raise ValueError("Uma amostra padrão precisa do CRM (escolha um padrão do catálogo)")
    else:
        valores["crm_id"] = None
    if qaqc == "duplicado":
        original = db.get(Sample, valores.get("amostra_original_id")) if valores.get("amostra_original_id") else None
        if original is None or original.company_id != company_id or original.eliminado_em is not None:
            raise ValueError("Um duplicado precisa da amostra original")
        if original.id == amostra_id:
            raise ValueError("Um duplicado não pode ser duplicado de si próprio")
        if original.project_id != projeto.id:
            raise ValueError("A amostra original tem de ser do mesmo projecto")
        if original.qaqc_tipo != "normal":
            raise ValueError("A amostra original tem de ser uma amostra normal")
    else:
        valores["amostra_original_id"] = None

    # F4-02 / F4-07: massas e volume
    humida, seca, volume = valores.get("massa_humida_kg"), valores.get("massa_seca_kg"), valores.get("volume_m3")
    if humida is not None and seca is not None and seca > humida:
        raise ValueError("A massa seca não pode ser maior do que a massa húmida")
    if tipo in TIPOS_BULK:
        faltam = [rotulo for campo, rotulo in (("volume_m3", "volume (m³)"), ("massa_humida_kg", "massa húmida"),
                                               ("massa_seca_kg", "massa seca")) if valores.get(campo) is None]
        if faltam:
            raise ValueError(f"Amostra {TIPOS[tipo].lower()}: indique {', '.join(faltam)}")
        if volume is not None and volume <= 0:
            raise ValueError("O volume tem de ser maior do que zero")
    if tipo == "minerais_indicadores" and not _texto(valores.get("fracao_mm")):
        raise ValueError("Amostra de minerais indicadores: indique a fracção granulométrica (mm)")

    # F4-04 / F4-07: envio, destino e cadeia de custódia
    if valores.get("destino") and valores["destino"] not in DESTINOS:
        raise ValueError(f"Destino inválido: use {', '.join(DESTINOS.values())}")
    if valores.get("laboratory_id"):
        laboratorio = db.get(Laboratory, valores["laboratory_id"])
        if laboratorio is None or laboratorio.company_id != company_id:
            raise ValueError("O laboratório de destino não existe na empresa")
    if valores.get("destino") == "laboratorio_externo" and not valores.get("laboratory_id"):
        raise ValueError("Com destino «laboratório externo», indique o laboratório")
    hoje = date.today()
    for campo, rotulo in (("data_envio", "envio"), ("data_recepcao", "recepção")):
        if valores.get(campo) and valores[campo] > hoje:
            raise ValueError(f"A data de {rotulo} não pode ser futura")
    if valores.get("data_envio") and valores.get("data_recepcao") and valores["data_recepcao"] < valores["data_envio"]:
        raise ValueError("A data de recepção não pode ser anterior à de envio")
    if valores.get("data_recepcao") and not valores.get("data_envio"):
        raise ValueError("Indique a data de envio antes da de recepção")
    enviada = valores.get("data_envio") or valores.get("estado") in ESTADOS_ENVIADA
    if enviada and (tipo in TIPOS_DIAMANTE or (diamante and tipo == "testemunho")):
        faltam = [r for c, r in (("destino", "destino"), ("lote", "lote / guia de remessa")) if not _texto(valores.get(c))]
        if tipo in TIPOS_BULK:
            custodia = valores.get("custodia") or {}
            faltam += [r for c, r in (("entregue_por", "quem entregou"), ("recebido_por", "quem recebeu"),
                                      ("data", "data da entrega"), ("selos", "selos")) if not _texto(custodia.get(c))]
        if faltam:
            raise ValueError(f"Para enviar a amostra falta: {', '.join(faltam)}")
    return valores


def tem_processamento(db: Session, sample_id: str) -> bool:
    return bool(db.scalar(select(func.count()).select_from(PlantProcessing).where(PlantProcessing.sample_id == sample_id)))


def avisos_amostra(db: Session | None, amostra: Sample) -> list[str]:
    avisos: list[str] = []
    densidade = amostra.densidade_aparente
    if amostra.tipo in TIPOS_BULK and densidade is not None \
            and not DENSIDADE_DIAMANTE[0] <= densidade <= DENSIDADE_DIAMANTE[1]:
        avisos.append(f"Densidade aparente fora de 1,8–3,2 t/m³ ({densidade:g} t/m³)")  # F4-J4
    if amostra.tipo == "volumetrica" and db is not None and amostra.id:  # F4-J3
        referencia = amostra.data_recolha or (amostra.criado_em.date() if amostra.criado_em else None)
        dias = (date.today() - referencia).days if referencia else 0
        limite = get_settings().dias_alerta_lavaria
        if dias > limite and not tem_processamento(db, amostra.id):
            avisos.append(f"Amostra volumétrica sem processamento na lavaria há {dias} dias (alerta a partir de {limite})")
    return avisos


def alertas_lavaria(db: Session, company_id: str, project_id: str | None = None) -> list[Sample]:
    """F4-J3: amostras volumétricas à espera de processamento há mais de N dias."""
    consulta = select(Sample).where(Sample.company_id == company_id, Sample.eliminado_em.is_(None),
                                    Sample.tipo == "volumetrica")
    if project_id:
        consulta = consulta.where(Sample.project_id == project_id)
    return [a for a in db.scalars(consulta) if any("sem processamento" in av for av in avisos_amostra(db, a))]
