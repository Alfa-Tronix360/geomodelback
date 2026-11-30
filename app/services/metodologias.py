"""Fase 5 — metodologias (§5B), classificação de recursos e critérios por categoria.

Princípio (§5B): os dados de base registam-se uma só vez; a metodologia é uma camada escolhida por
projecto que define fases, categorias, critérios e relatórios. Tudo o que é configurável (fases,
entregáveis, categorias, malhas, condicionantes, correspondências, edições do código) vem do menu
Catálogos (F2-12, F2-13).
"""
from __future__ import annotations

import math
import re
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssayResult, CatalogItem, DiamondResult, DrillHole, Project, QaqcBatch, ResourceEstimate, Sample, agora,
)
from app.services.catalogos import METODOLOGIAS, itens
from app.services.qaqc import SEM_LOTE

GRUPOS_COMPLEXIDADE = ("I", "II", "III", "IV")
# JORC, SAMREC e NI 43-101 usam as mesmas categorias de recursos (§5B.C, coluna «JORC / SAMREC»)
FAMILIA_JORC = ("JORC", "SAMREC", "NI 43-101")
CATEGORIAS_PADRAO = {
    "GKZ": ["P3", "P2", "P1", "C2", "C1", "B", "A"],
    "JORC": ["Exploration Target", "Inferido", "Indicado", "Medido"],
}
# F5-17: estas categorias exigem QA/QC aprovado
EXIGEM_QAQC = {"Indicado", "Medido", "C1", "B", "A"}
NIVEIS_CRITERIO = ("alta", "média", "baixa")
# F5-16: critérios JORC/SAMREC
CRITERIOS_JORC = {
    "confianca_geologica": "Confiança geológica",
    "confianca_teores": "Confiança nos teores",
    "continuidade": "Continuidade (geológica e de teores)",
    "qualidade_dados": "Qualidade dos dados (QA/QC)",
    "rpeee": "Perspectivas razoáveis de extracção económica (RPEEE)",
}
ESTADOS_ENTREGAVEL = ("pendente", "fechado", "justificado")


def familia(metodologia: str | None) -> str | None:
    if metodologia is None:
        return None
    return "JORC" if metodologia in FAMILIA_JORC else metodologia


def validar_metodologia(valor: str | None, campo: str = "metodologia") -> str | None:
    if valor in (None, ""):
        return None
    if valor not in METODOLOGIAS:
        raise ValueError(f"{campo}: use uma de {', '.join(METODOLOGIAS)}")
    return valor


# ---------------------------------------------------------------- categorias (F5-01, F5-14)
def categorias(db: Session, company_id: str, metodologia: str | None) -> list[str]:
    """Categorias da metodologia, do catálogo (ordem do catálogo); sem catálogo usa as do guia."""
    if not metodologia:
        return []
    nomes = [c.nome for c in itens(db, company_id, "categoria")
             if (c.atributos or {}).get("metodologia") == metodologia]
    if not nomes and metodologia in FAMILIA_JORC:
        nomes = [c.nome for c in itens(db, company_id, "categoria")
                 if (c.atributos or {}).get("metodologia") == "JORC"]
    return nomes or CATEGORIAS_PADRAO.get(familia(metodologia) or "", [])


def validar_categoria(db: Session, company_id: str, metodologia: str | None, categoria: str | None,
                      campo: str = "categoria") -> None:
    if not categoria:
        return
    if not metodologia:
        raise ValueError(f"Indique a metodologia (norma) antes da {campo}")
    validas = categorias(db, company_id, metodologia)
    if categoria not in validas:
        raise ValueError(f"{campo} «{categoria}» não existe em {metodologia}: use {', '.join(validas)}")


def sugerir_correspondencia(db: Session, company_id: str, de_metodologia: str | None, de_categoria: str | None,
                            para_metodologia: str | None) -> list[dict]:
    """F5-14: correspondência SUGERIDA (nunca automática) entre categorias, do catálogo §5B.C."""
    if not (de_metodologia and de_categoria and para_metodologia):
        return []
    de_f, para_f = familia(de_metodologia), familia(para_metodologia)
    sugestoes: list[dict] = []
    for item in itens(db, company_id, "correspondencia"):
        a = item.atributos or {}
        ida = (familia(a.get("de_metodologia")), a.get("de_categoria"), familia(a.get("para_metodologia")),
               a.get("para_categoria"))
        if ida[0] == de_f and ida[1] == de_categoria and ida[2] == para_f:
            sugestoes.append({"categoria": ida[3], "nota": item.nome, "descricao": item.descricao})
        elif ida[2] == de_f and ida[3] == de_categoria and ida[0] == para_f:  # sentido inverso
            sugestoes.append({"categoria": ida[1], "nota": item.nome, "descricao": item.descricao})
    validas = set(categorias(db, company_id, para_metodologia))
    vistas: set[str] = set()
    saida = []
    for s in sugestoes:
        if s["categoria"] in vistas or (validas and s["categoria"] not in validas):
            continue
        vistas.add(s["categoria"])
        saida.append(s)
    return saida


# ---------------------------------------------------------------- QA/QC (F5-17)
def estado_qaqc(db: Session, company_id: str, project_id: str, target_id: str | None = None) -> dict:
    """Lotes com amostras analisadas (resultados de laboratório ou de diamantes) e a sua decisão QA/QC.

    F5-17: sem QA/QC aprovado em todos estes lotes a estimativa não passa a Indicado/Medido (C1, B, A).
    """
    consulta = select(Sample).where(Sample.company_id == company_id, Sample.project_id == project_id,
                                    Sample.eliminado_em.is_(None), Sample.qaqc_tipo == "normal")
    if target_id:
        consulta = consulta.where(Sample.target_id == target_id)
    amostras = list(db.scalars(consulta))
    ids = [a.id for a in amostras]
    com_resultados: set[str] = set()
    if ids:
        com_resultados |= set(db.scalars(select(AssayResult.sample_id).where(
            AssayResult.sample_id.in_(ids), AssayResult.estado != "rejeitado")))
        com_resultados |= set(db.scalars(select(DiamondResult.sample_id).where(DiamondResult.sample_id.in_(ids))))
    lotes = sorted({a.lote or SEM_LOTE for a in amostras if a.id in com_resultados})
    decisoes = {d.lote: d.estado for d in db.scalars(select(QaqcBatch).where(
        QaqcBatch.company_id == company_id, QaqcBatch.project_id == project_id))}
    por_lote = [{"lote": l, "estado": decisoes.get(l, "pendente")} for l in lotes]
    nao_aprovados = [l["lote"] for l in por_lote if l["estado"] != "aprovado"]
    return {"lotes": por_lote, "amostras_analisadas": len(com_resultados),
            "aprovado": bool(lotes) and not nao_aprovados, "nao_aprovados": nao_aprovados}


def mensagem_qaqc(estado: dict) -> str:
    if not estado["lotes"]:
        return "não há amostras analisadas com lote QA/QC"
    return "lotes sem QA/QC aprovado: " + ", ".join(estado["nao_aprovados"])


# ---------------------------------------------------------------- malha (F5-15, F5-17)
def _xy(furo: DrillHole) -> tuple[float, float] | None:
    if furo.latitude is not None and furo.longitude is not None:
        # projecção local (equirectangular): suficiente para distâncias de centenas de metros
        return (furo.longitude * 111_320 * math.cos(math.radians(furo.latitude)), furo.latitude * 110_540)
    if furo.x is not None and furo.y is not None:
        return (furo.x, furo.y)
    return None


def espacamento_real(db: Session, company_id: str, project_id: str, target_id: str | None = None) -> dict:
    """Espaçamento real da malha: mediana da distância de cada furo ao vizinho mais próximo (m)."""
    consulta = select(DrillHole).where(DrillHole.company_id == company_id, DrillHole.project_id == project_id,
                                       DrillHole.eliminado_em.is_(None), DrillHole.estado != "planeado")
    if target_id:
        consulta = consulta.where(DrillHole.target_id == target_id)
    pontos = [p for p in (_xy(f) for f in db.scalars(consulta)) if p]
    if len(pontos) < 2:
        return {"furos": len(pontos), "espacamento_m": None}
    vizinhos = []
    for i, (x1, y1) in enumerate(pontos):
        vizinhos.append(min(math.hypot(x1 - x2, y1 - y2) for j, (x2, y2) in enumerate(pontos) if j != i))
    return {"furos": len(pontos), "espacamento_m": round(median(vizinhos), 1)}


def _numero(texto) -> float | None:
    m = re.search(r"\d+(?:[.,]\d+)?", str(texto or ""))
    return float(m.group().replace(",", ".")) if m else None


def malha_exigida(db: Session, company_id: str, metodologia: str | None, categoria: str | None,
                  grupo: str | None) -> dict | None:
    """Linha da tabela de malhas (catálogo) para a categoria e o grupo de complexidade."""
    if not (metodologia and categoria):
        return None
    linhas = [m for m in itens(db, company_id, "malha")
              if familia((m.atributos or {}).get("metodologia")) == familia(metodologia)]
    if not linhas:
        return None
    candidatas = [m for m in linhas if (m.atributos or {}).get("categoria") == categoria
                  and (m.atributos or {}).get("grupo_complexidade") in (grupo, None, "")]
    candidatas.sort(key=lambda m: (m.atributos or {}).get("grupo_complexidade") != grupo)
    if candidatas:
        a = candidatas[0].atributos or {}
        return {"espacamento": a.get("espacamento_m"), "espacamento_m": _numero(a.get("espacamento_m")),
                "grupo_complexidade": a.get("grupo_complexidade"), "codigo": candidatas[0].codigo}
    # a tabela existe para o grupo mas não tem a categoria: a categoria não é admitida nesse grupo
    if grupo and any((m.atributos or {}).get("grupo_complexidade") == grupo for m in linhas):
        return {"espacamento": None, "espacamento_m": None, "grupo_complexidade": grupo, "nao_admitida": True}
    return None


# ---------------------------------------------------------------- alertas da estimativa (F5-17)
def alertas_estimativa(db: Session, est: ResourceEstimate, projeto: Project | None = None) -> list[dict]:
    projeto = projeto or db.get(Project, est.project_id)
    alertas: list[dict] = []

    def alerta(codigo: str, nivel: str, mensagem: str) -> None:
        alertas.append({"codigo": codigo, "nivel": nivel, "mensagem": mensagem})

    classes = [(est.metodologia, est.categoria), (est.metodologia_secundaria, est.categoria_secundaria)]
    if any(c in EXIGEM_QAQC for _, c in classes if c):
        q = estado_qaqc(db, est.company_id, est.project_id, est.target_id)
        if not q["aprovado"]:
            alerta("F5-17-QAQC", "erro", f"Sem QA/QC aprovado ({mensagem_qaqc(q)}): a estimativa não pode ser "
                                         "Indicado/Medido (C1, B, A).")
    real = espacamento_real(db, est.company_id, est.project_id, est.target_id)
    grupo = projeto.grupo_complexidade if projeto else None
    for metodologia, categoria in classes:
        if not categoria:
            continue
        exigida = malha_exigida(db, est.company_id, metodologia, categoria, grupo)
        if exigida is None:
            continue
        if exigida.get("nao_admitida"):
            alerta("F5-09", "erro", f"A categoria {categoria} não é admitida no grupo de complexidade {grupo} "
                                    "(tabela de malhas).")
        elif exigida["espacamento_m"]:
            if real["espacamento_m"] is None:
                alerta("F5-17-MALHA", "aviso", f"Malha exigida para {categoria}: {exigida['espacamento']} m; "
                                               "não há furos suficientes com coordenadas para medir a malha real.")
            elif real["espacamento_m"] > exigida["espacamento_m"]:
                alerta("F5-17-MALHA", "erro", f"Malha real ≈{real['espacamento_m']:g} m ({real['furos']} furos) "
                                              f"não cumpre a malha exigida para {categoria}: {exigida['espacamento']} m.")
    if est.metodologia == "GKZ" and projeto and not projeto.grupo_complexidade:
        alerta("F5-09", "aviso", "Metodologia russa: indique o grupo de complexidade do jazigo (I a IV) no projecto.")
    if est.metodologia in FAMILIA_JORC and est.categoria and est.categoria != "Exploration Target":
        pc = est.pessoa_competente or {}
        if not pc.get("nome"):
            alerta("F5-10", "aviso", "Falta a Pessoa Competente (nome, organismo profissional e nº de membro).")
        if not est.edicao_codigo:
            alerta("F5-10", "aviso", "Falta a edição do código de reporte.")
    if est.categoria == "Exploration Target":
        alerta("§5B.C", "aviso", "Exploration Target só se reporta como intervalo de tonelagem e teor, "
                                 "com a advertência exigida pelo código.")
    if projeto and projeto.metodologia_secundaria and not est.categoria_secundaria and est.categoria:
        alerta("F5-08", "aviso", f"O projecto tem dupla apresentação ({projeto.metodologia_secundaria}): "
                                 "atribua a categoria secundária (a correspondência é só sugerida).")
    if est.categoria and not est.data_referencia:
        alerta("F5-02", "aviso", "Falta a data de referência da estimativa.")
    if est.unidade_metal == "ct" and est.teor_medio is not None and not est.corte_inferior_mm:
        alerta("F4-J2", "aviso", "Indique o corte inferior: o teor só é comparável com o mesmo corte.")
    return alertas


def registar_classificacao(est: ResourceEstimate, utilizador_id: str, justificacao: str | None) -> None:
    """F5-14: a plataforma regista quem atribuiu a categoria, quando e com que justificação."""
    est.classificacao_por = utilizador_id
    est.classificacao_em = agora()
    est.classificacao_justificacao = justificacao


def validar_criterios(criterios: dict | None) -> dict | None:
    """F5-16: {critério: {nivel: alta|média|baixa, comentario}}."""
    if criterios is None:
        return None
    saida = {}
    for chave, valor in criterios.items():
        if chave not in CRITERIOS_JORC:
            raise ValueError(f"Critério desconhecido: {chave}")
        valor = valor or {}
        nivel = valor.get("nivel")
        if nivel not in (None, "", *NIVEIS_CRITERIO):
            raise ValueError(f"{CRITERIOS_JORC[chave]}: nível tem de ser alta, média ou baixa")
        saida[chave] = {"nivel": nivel or None, "comentario": (valor.get("comentario") or "").strip() or None}
    return saida


# ---------------------------------------------------------------- fases e entregáveis (F5-11 a F5-13)
def fases(db: Session, company_id: str, metodologia: str | None) -> list[CatalogItem]:
    if not metodologia:
        return []
    todas = itens(db, company_id, "fase")
    proprias = [f for f in todas if (f.atributos or {}).get("metodologia") == metodologia]
    if proprias:
        return proprias
    return [f for f in todas if familia((f.atributos or {}).get("metodologia")) == familia(metodologia)]


def entregaveis_da_fase(db: Session, company_id: str, fase_codigo: str) -> list[dict]:
    return [{"codigo": e.codigo, "nome": e.nome, "fase": fase_codigo,
             "obrigatorio": bool((e.atributos or {}).get("obrigatorio", True)),
             "estado": "pendente", "justificacao": None, "por": None, "em": None}
            for e in itens(db, company_id, "entregavel") if (e.atributos or {}).get("fase") == fase_codigo]


def entregaveis_em_falta(projeto: Project) -> list[dict]:
    """F5-12: entregáveis obrigatórios ainda não fechados nem justificados."""
    return [e for e in (projeto.entregaveis or [])
            if e.get("obrigatorio", True) and e.get("estado") not in ("fechado", "justificado")]


def validar_condicionantes(db: Session, company_id: str, valores: dict | None) -> dict | None:
    """F5-15: valores das condicionantes (кондиции) do projecto, com os códigos do catálogo."""
    if valores is None:
        return None
    codigos = {c.codigo: c for c in itens(db, company_id, "condicionante", so_activos=False)}
    saida = {}
    for codigo, valor in valores.items():
        if codigo not in codigos:
            raise ValueError(f"Condicionante desconhecida: {codigo}")
        if valor in (None, ""):
            continue
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            raise ValueError(f"{codigos[codigo].nome}: valor numérico inválido") from None
        if numero < 0:
            raise ValueError(f"{codigos[codigo].nome}: o valor não pode ser negativo")
        saida[codigo] = numero
    return saida


def validar_pessoa_competente(valor: dict | None) -> dict | None:
    if valor is None:
        return None
    pc = {k: (str(valor.get(k) or "").strip() or None) for k in ("nome", "organismo", "numero_membro")}
    if not any(pc.values()):
        return None
    if not pc["nome"]:
        raise ValueError("Pessoa Competente: indique o nome")
    return pc
