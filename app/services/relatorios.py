"""Relatórios e exportação — Fase 6 (F6-01 a F6-09).

- F6-01 exportação para os softwares de modelação: collar, survey, assay e lithology (CSV, ou ZIP com os quatro);
- F6-05 teores de diamantes (ct/100 t) por intervalo para modelação;
- F6-02 relatório mensal de sondagens (metros, furos, custos);
- F6-03 relatório QA/QC por lote;
- F6-04 ficha do furo em PDF (log litológico + resultados);
- F6-06 dupla apresentação (GKZ lado a lado com JORC/SAMREC);
- F6-07 relatório russo de cálculo de reservas (blocos × categorias + condicionantes aprovadas);
- F6-08 declaração de recursos JORC/SAMREC com a declaração da Pessoa Competente e a Table 1 anexa.
"""
from __future__ import annotations

import csv
import io
import zipfile
from calendar import monthrange
from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssayResult, CatalogItem, DiamondResult, DrillHole, DrillInterval, DrillSurvey, Laboratory, Lithology,
    Project, ResourceEstimate, Sample, Target, User,
)
from app.services import diamantes as dia
from app.services import logging_furo
from app.services import metodologias as met
from app.services import qaqc
from app.services.catalogos import itens
from app.services.documentos import Documento, Quebra, Tabela, Texto, Titulo, numero

MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro")
ABAIXO_LD = ("metade", "ld", "negativo", "vazio")


# ---------------------------------------------------------------- utilitários
def para_csv(colunas: list[str], linhas: list[list[Any]]) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, lineterminator="\n")
    escritor.writerow(colunas)
    for linha in linhas:
        escritor.writerow(["" if v is None else v for v in linha])
    return saida.getvalue()


def _furos(db: Session, company_id: str, project_id: str) -> list[DrillHole]:
    return list(db.scalars(select(DrillHole).where(
        DrillHole.company_id == company_id, DrillHole.project_id == project_id,
        DrillHole.eliminado_em.is_(None)).order_by(DrillHole.codigo)))


def _nome_utilizador(db: Session, user_id: str | None) -> str | None:
    if not user_id:
        return None
    u = db.get(User, user_id)
    return u.nome if u else None


def _data(d: date | None) -> str | None:
    return d.strftime("%d/%m/%Y") if d else None


# ---------------------------------------------------------------- F6-01 exportação para modelação
def _collar(db: Session, furos: list[DrillHole]) -> tuple[list[str], list[list]]:
    alvos = {a.id: a.codigo for a in db.scalars(select(Target).where(
        Target.id.in_({f.target_id for f in furos if f.target_id})))} if furos else {}
    colunas = ["HOLEID", "X", "Y", "Z", "MAXDEPTH", "AZIMUTH", "DIP", "CRS", "LATITUDE", "LONGITUDE",
               "HOLETYPE", "DIAMETER", "STATUS", "TARGET", "START_DATE", "END_DATE"]
    linhas = [[f.codigo, f.x, f.y, f.z, f.profundidade_final or f.profundidade_prevista, f.azimute, f.inclinacao,
               f.sistema_coordenadas, f.latitude, f.longitude, f.tipo, f.diametro, f.estado,
               alvos.get(f.target_id), f.data_inicio.isoformat() if f.data_inicio else None,
               f.data_fim.isoformat() if f.data_fim else None] for f in furos]
    return colunas, linhas


def _survey(db: Session, furos: list[DrillHole]) -> tuple[list[str], list[list]]:
    linhas = []
    for f in furos:
        surveys = list(db.scalars(select(DrillSurvey).where(DrillSurvey.drill_hole_id == f.id)
                                  .order_by(DrillSurvey.profundidade)))
        # os softwares precisam de uma orientação à boca do furo: usa a do colar se não houver survey a 0 m
        if (not surveys or surveys[0].profundidade > 0) and f.azimute is not None and f.inclinacao is not None:
            linhas.append([f.codigo, 0.0, f.azimute, f.inclinacao, "colar"])
        linhas += [[f.codigo, s.profundidade, s.azimute, s.inclinacao, s.metodo] for s in surveys]
    return ["HOLEID", "DEPTH", "AZIMUTH", "DIP", "METHOD"], linhas


def _lithology(db: Session, furos: list[DrillHole]) -> tuple[list[str], list[list]]:
    linhas = []
    litos = {l.id: l for l in db.scalars(select(Lithology).where(
        Lithology.company_id == furos[0].company_id))} if furos else {}
    for f in furos:
        for i in db.scalars(select(DrillInterval).where(DrillInterval.drill_hole_id == f.id)
                            .order_by(DrillInterval.de)):
            lito = litos.get(i.lithology_id)
            linhas.append([f.codigo, i.de, i.ate, lito.codigo if lito else None, lito.nome if lito else None,
                           i.alteracao, i.grau_alteracao,
                           None if i.zona_mineralizada is None else ("Y" if i.zona_mineralizada else "N"),
                           i.dominio, i.xenolitos_pct, i.xenolitos_tipo,
                           None if i.indicadores_visiveis is None else ("Y" if i.indicadores_visiveis else "N"),
                           i.indicadores_quais, i.contacto, i.cor, i.granulometria, i.recuperacao_pct, i.rqd_pct,
                           i.descricao])
    colunas = ["HOLEID", "FROM", "TO", "LITH", "LITH_NAME", "ALTERATION", "ALT_GRADE", "MIN_ZONE", "DOMAIN",
               "XENO_PCT", "XENO_TYPE", "INDICATORS", "INDICATORS_LIST", "CONTACT", "COLOUR", "GRAIN_SIZE",
               "RECOVERY_PCT", "RQD_PCT", "DESCRIPTION"]
    return colunas, linhas


def _resultado_preferido(lista: list[AssayResult]) -> AssayResult:
    """Vários resultados do mesmo parâmetro: o validado mais recente; senão o mais recente."""
    return sorted(lista, key=lambda r: (r.estado == "validado", r.data_resultado or date.min, r.criado_em))[-1]


def _valor_ld(r: AssayResult, regra: str):
    if not r.abaixo_ld:
        return r.valor
    ld = r.limite_deteccao or r.valor
    return {"metade": round(ld / 2, 6), "ld": ld, "negativo": -ld, "vazio": None}[regra]


def _assay(db: Session, furos: list[DrillHole], regra_ld: str = "metade") -> tuple[list[str], list[list]]:
    if regra_ld not in ABAIXO_LD:
        raise ValueError(f"Valores abaixo do LD: use {', '.join(ABAIXO_LD)}")
    por_furo = {f.id: f for f in furos}
    amostras = list(db.scalars(select(Sample).where(
        Sample.drill_hole_id.in_(list(por_furo)), Sample.eliminado_em.is_(None), Sample.qaqc_tipo == "normal")
        .order_by(Sample.drill_hole_id, Sample.de))) if furos else []
    resultados: dict[str, dict[str, list[AssayResult]]] = defaultdict(lambda: defaultdict(list))
    colunas_param: dict[str, None] = {}
    if amostras:
        for r in db.scalars(select(AssayResult).where(AssayResult.sample_id.in_([a.id for a in amostras]),
                                                      AssayResult.estado != "rejeitado")):
            coluna = f"{r.parametro}_{r.unidade}".replace(" ", "").replace("/", "_per_")
            colunas_param[coluna] = None
            resultados[r.sample_id][coluna].append(r)
    params = sorted(colunas_param)
    linhas = []
    for a in amostras:
        if a.de is None or a.ate is None:
            continue
        valores = []
        for c in params:
            lista = resultados[a.id].get(c)
            valores.append(_valor_ld(_resultado_preferido(lista), regra_ld) if lista else None)
        linhas.append([por_furo[a.drill_hole_id].codigo, a.de, a.ate, a.codigo, *valores])
    return ["HOLEID", "FROM", "TO", "SAMPLEID", *params], linhas


def _diamantes_intervalo(db: Session, furos: list[DrillHole]) -> tuple[list[str], list[list]]:
    """F6-05: teores de diamantes por intervalo (ct/100 t), para modelação."""
    por_furo = {f.id: f for f in furos}
    linhas = []
    if furos:
        consulta = (select(DiamondResult, Sample).join(Sample, Sample.id == DiamondResult.sample_id)
                    .where(Sample.drill_hole_id.in_(list(por_furo)), Sample.eliminado_em.is_(None))
                    .order_by(Sample.drill_hole_id, Sample.de))
        for r, a in db.execute(consulta):
            t = dia.teores(db, r)
            linhas.append([por_furo[a.drill_hole_id].codigo, a.de, a.ate, a.codigo, r.numero_pedras, r.peso_total_ct,
                           t["massa_tratada_t"], t["corte_inferior_mm"], t["teor_ct_t"], t["teor_ct_100t"],
                           t["teor_ct_m3"], r.maior_pedra_ct])
    return ["HOLEID", "FROM", "TO", "SAMPLEID", "STONES", "CARATS", "TREATED_T", "BOTTOM_CUT_MM", "CT_T",
            "CT_100T", "CT_M3", "LARGEST_STONE_CT"], linhas


TABELAS_MODELACAO = {
    "collar": _collar,
    "survey": _survey,
    "assay": _assay,
    "lithology": _lithology,
    "diamantes": _diamantes_intervalo,
}


def exportar_modelacao(db: Session, company_id: str, project_id: str, tabela: str, regra_ld: str = "metade") -> str:
    if tabela not in TABELAS_MODELACAO:
        raise ValueError(f"Tabela de exportação: {', '.join(TABELAS_MODELACAO)}")
    furos = _furos(db, company_id, project_id)
    funcao = TABELAS_MODELACAO[tabela]
    colunas, linhas = funcao(db, furos, regra_ld) if tabela == "assay" else funcao(db, furos)
    return para_csv(colunas, linhas)


def exportar_modelacao_zip(db: Session, company_id: str, project_id: str, prefixo: str,
                           regra_ld: str = "metade") -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for tabela in TABELAS_MODELACAO:
            texto = exportar_modelacao(db, company_id, project_id, tabela, regra_ld)
            if tabela == "diamantes" and texto.count("\n") <= 1:
                continue  # projecto sem resultados de diamantes
            z.writestr(f"{prefixo}_{tabela}.csv", texto)
    return saida.getvalue()


# ---------------------------------------------------------------- F6-02 relatório mensal de sondagens
def mensal_sondagens(db: Session, company_id: str, ano: int, mes: int, project_id: str | None = None) -> dict:
    if not 1 <= mes <= 12:
        raise ValueError("Mês inválido (1 a 12)")
    inicio, fim = date(ano, mes, 1), date(ano, mes, monthrange(ano, mes)[1])
    consulta = select(DrillHole).where(DrillHole.company_id == company_id, DrillHole.eliminado_em.is_(None),
                                       DrillHole.data_inicio.is_not(None), DrillHole.data_inicio <= fim)
    if project_id:
        consulta = consulta.where(DrillHole.project_id == project_id)
    projectos = {p.id: p for p in db.scalars(select(Project).where(Project.company_id == company_id))}
    linhas, por_sonda = [], defaultdict(lambda: {"furos": 0, "metros": 0.0, "custo_usd": 0.0})
    tot = {"furos_concluidos": 0, "furos_em_curso": 0, "furos_iniciados": 0, "metros_concluidos": 0.0,
           "metros_planeados_iniciados": 0.0, "custo_usd": 0.0}
    for f in db.scalars(consulta.order_by(DrillHole.data_inicio, DrillHole.codigo)):
        if f.data_fim is not None and f.data_fim < inicio:
            continue  # concluído antes do mês
        concluido = f.data_fim is not None and inicio <= f.data_fim <= fim
        iniciado = inicio <= f.data_inicio <= fim
        em_curso = f.data_fim is None or f.data_fim > fim
        situacao = "concluído" if concluido else "em curso" if em_curso else "—"
        if f.estado == "abandonado":
            situacao = "abandonado"
        metros = (f.profundidade_final or 0.0) if concluido else 0.0
        custo = (f.custo_usd or 0.0) if concluido else 0.0
        linhas.append({"projecto": projectos[f.project_id].codigo if f.project_id in projectos else None,
                       "furo": f.codigo, "tipo": f.tipo, "diametro": f.diametro, "sonda": f.sonda,
                       "empreiteiro": f.empreiteiro, "inicio": f.data_inicio.isoformat(),
                       "fim": f.data_fim.isoformat() if f.data_fim else None, "situacao": situacao,
                       "profundidade_prevista": f.profundidade_prevista, "profundidade_final": f.profundidade_final,
                       "metros_no_mes": metros, "custo_usd": f.custo_usd if concluido else None,
                       "custo_por_metro": round(f.custo_usd / f.profundidade_final, 2)
                       if concluido and f.custo_usd and f.profundidade_final else None})
        tot["furos_concluidos"] += concluido
        tot["furos_em_curso"] += em_curso and f.estado != "abandonado"
        tot["furos_iniciados"] += iniciado
        tot["metros_concluidos"] += metros
        tot["custo_usd"] += custo
        if iniciado:
            tot["metros_planeados_iniciados"] += f.profundidade_prevista or 0.0
        if concluido:
            s = por_sonda[f.sonda or "(sem sonda)"]
            s["furos"] += 1
            s["metros"] += metros
            s["custo_usd"] += custo
    tot = {k: round(v, 2) if isinstance(v, float) else int(v) for k, v in tot.items()}
    tot["custo_por_metro"] = round(tot["custo_usd"] / tot["metros_concluidos"], 2) \
        if tot["custo_usd"] and tot["metros_concluidos"] else None
    return {"ano": ano, "mes": mes, "periodo": f"{MESES[mes - 1]} de {ano}", "furos": linhas, "totais": tot,
            "por_sonda": [{"sonda": k, **{c: round(v, 2) if isinstance(v, float) else v for c, v in s.items()}}
                          for k, s in sorted(por_sonda.items())],
            "nota": "Os metros e o custo de um furo contam no mês em que é concluído (data de fim)."}


def mensal_sondagens_csv(rel: dict) -> str:
    colunas = ["projecto", "furo", "tipo", "diametro", "sonda", "empreiteiro", "inicio", "fim", "situacao",
               "profundidade_prevista", "profundidade_final", "metros_no_mes", "custo_usd", "custo_por_metro"]
    return para_csv(colunas, [[l[c] for c in colunas] for l in rel["furos"]])


def mensal_sondagens_documento(rel: dict, empresa: str | None) -> Documento:
    t = rel["totais"]
    return Documento(
        titulo=f"Relatório mensal de sondagens — {rel['periodo']}",
        cabecalho=[("Empresa", empresa or "—"), ("Furos concluídos", t["furos_concluidos"]),
                   ("Metros concluídos", t["metros_concluidos"]), ("Custo (USD)", t["custo_usd"]),
                   ("Custo por metro (USD/m)", t["custo_por_metro"])],
        blocos=[
            Titulo("Resumo"),
            Tabela(["Furos iniciados", "Furos concluídos", "Furos em curso", "Metros planeados (iniciados)",
                    "Metros concluídos", "Custo (USD)", "USD/m"],
                   [[t["furos_iniciados"], t["furos_concluidos"], t["furos_em_curso"],
                     t["metros_planeados_iniciados"], t["metros_concluidos"], t["custo_usd"], t["custo_por_metro"]]]),
            Titulo("Por sonda (furos concluídos)"),
            Tabela(["Sonda", "Furos", "Metros", "Custo (USD)"],
                   [[s["sonda"], s["furos"], s["metros"], s["custo_usd"]] for s in rel["por_sonda"]]),
            Titulo("Furos"),
            Tabela(["Projecto", "Furo", "Tipo", "Diâm.", "Sonda", "Empreiteiro", "Início", "Fim", "Situação",
                    "Prev. (m)", "Final (m)", "Metros no mês", "Custo (USD)", "USD/m"],
                   [[l["projecto"], l["furo"], l["tipo"], l["diametro"], l["sonda"], l["empreiteiro"], l["inicio"],
                     l["fim"], l["situacao"], l["profundidade_prevista"], l["profundidade_final"], l["metros_no_mes"],
                     l["custo_usd"], l["custo_por_metro"]] for l in rel["furos"]],
                   larguras=[1.2, 1, .9, .6, 1, 1.2, 1, 1, 1, .8, .8, .9, 1, .7]),
            Texto(rel["nota"], italico=True),
        ])


# ---------------------------------------------------------------- F6-03 QA/QC por lote
def qaqc_lote_documento(db: Session, company_id: str, projeto: Project, lote: str) -> Documento:
    analise = qaqc.analisar(db, company_id, projeto.id, lote)
    if not analise:
        raise ValueError(f"O lote «{lote}» não tem amostras no projecto")
    l = analise[0]
    rotulo = {"aprovado": "Aprovado", "rejeitado": "Rejeitado", "pendente": "Pendente"}.get(l["estado"], l["estado"])
    blocos = [
        Titulo("Decisão"),
        Tabela(["Estado", "Sugestão da plataforma", "Controlos", "Falhas", "Avisos", "Decidido por", "Em", "Comentário"],
               [[rotulo, l["sugestao"], l["controlos"], l["falhas"], l["avisos"],
                 _nome_utilizador(db, l["decidido_por"]), (l["decidido_em"] or "")[:16].replace("T", " ") or None,
                 l["comentario"]]]),
        Titulo("Padrões (CRM)"),
        Tabela(["Amostra", "CRM", "Parâmetro", "Unidade", "Valor", "Certificado", "Desvio", "z", "Estado"],
               [[c["amostra"], c["crm"], c["parametro"], c["unidade"], c["valor"], c["certificado"], c["desvio"],
                 c["z"], c["estado"]] for c in l["padroes"]]),
        Texto("Critério: |z| > 3 falha; |z| > 2 aviso.", italico=True),
        Titulo("Brancos"),
        Tabela(["Amostra", "Parâmetro", "Unidade", "Valor", "<LD", "Limite de detecção", "Estado"],
               [[c["amostra"], c["parametro"], c["unidade"], c["valor"], c["abaixo_ld"], c["limite_deteccao"],
                 c["estado"]] for c in l["brancos"]]),
        Texto(f"Critério: valor acima de {numero(qaqc.BRANCO_FATOR_LD, 0)} × LD falha.", italico=True),
        Titulo("Duplicados"),
        Tabela(["Original", "Duplicado", "Parâmetro", "Unidade", "Original", "Duplicado", "Diferença (%)", "Estado"],
               [[c["original"], c["duplicado"], c["parametro"], c["unidade"], c["valor_original"], c["valor_duplicado"],
                 c["diferenca_relativa_pct"], c["estado"]] for c in l["duplicados"]]),
        Texto(f"Critério: diferença relativa acima de {numero(qaqc.DUPLICADO_DIF_MAX * 100, 0)} % falha.", italico=True),
    ]
    return Documento(titulo=f"Relatório QA/QC — lote {lote}",
                     cabecalho=[("Projecto", f"{projeto.codigo} — {projeto.nome}"), ("Lote", lote),
                                ("Amostras no lote", l["amostras"])], blocos=blocos)


# ---------------------------------------------------------------- F6-04 ficha do furo
def ficha_furo_documento(db: Session, furo: DrillHole) -> Documento:
    projeto = db.get(Project, furo.project_id)
    alvo = db.get(Target, furo.target_id) if furo.target_id else None
    calc = logging_furo.calcular(db, furo.id)
    litos = {l.id: l for l in db.scalars(select(Lithology).where(Lithology.company_id == furo.company_id))}
    intervalos = list(db.scalars(select(DrillInterval).where(DrillInterval.drill_hole_id == furo.id)
                                 .order_by(DrillInterval.de)))
    surveys = list(db.scalars(select(DrillSurvey).where(DrillSurvey.drill_hole_id == furo.id)
                              .order_by(DrillSurvey.profundidade)))
    amostras = list(db.scalars(select(Sample).where(Sample.drill_hole_id == furo.id, Sample.eliminado_em.is_(None))
                               .order_by(Sample.de, Sample.codigo)))
    colunas_param: dict[str, None] = {}
    valores: dict[str, dict[str, list[AssayResult]]] = defaultdict(lambda: defaultdict(list))
    if amostras:
        for r in db.scalars(select(AssayResult).where(AssayResult.sample_id.in_([a.id for a in amostras]),
                                                      AssayResult.estado != "rejeitado")):
            chave = f"{r.parametro} ({r.unidade})"
            colunas_param[chave] = None
            valores[r.sample_id][chave].append(r)
    params = sorted(colunas_param)

    def _teor(a: Sample, p: str) -> str | None:
        lista = valores[a.id].get(p)
        if not lista:
            return None
        r = _resultado_preferido(lista)
        return f"<{numero(r.limite_deteccao or r.valor, 4)}" if r.abaixo_ld else numero(r.valor, 4)

    blocos = [
        Titulo("Identificação"),
        Tabela(["Campo", "Valor", "Campo", "Valor"], [
            ["Projecto", f"{projeto.codigo} — {projeto.nome}" if projeto else None, "Alvo", alvo.codigo if alvo else None],
            ["Tipo", furo.tipo, "Diâmetro", furo.diametro],
            ["Estado", furo.estado, "Motivo de abandono", furo.motivo_abandono],
            ["X / Y / Z", " / ".join(numero(v) for v in (furo.x, furo.y, furo.z)), "Sistema de coordenadas",
             furo.sistema_coordenadas],
            ["Latitude / Longitude", f"{numero(furo.latitude, 6)} / {numero(furo.longitude, 6)}",
             "Levantamento do colar", furo.metodo_levantamento],
            ["Azimute / Inclinação", f"{numero(furo.azimute, 1)}° / {numero(furo.inclinacao, 1)}°",
             "Profundidade prevista / final (m)",
             f"{numero(furo.profundidade_prevista)} / {numero(furo.profundidade_final)}"],
            ["Sonda", furo.sonda, "Empreiteiro", furo.empreiteiro],
            ["Geólogo", _nome_utilizador(db, furo.geologo_id), "Período",
             f"{_data(furo.data_inicio) or '—'} a {_data(furo.data_fim) or '—'}"],
            ["Espessura de cobertura (m)", calc["espessura_cobertura"], "Topo do kimberlito (m)", calc["topo_kimberlito"]],
        ], larguras=[1.2, 2, 1.4, 2]),
        Titulo("Surveys"),
        Tabela(["Profundidade (m)", "Azimute (°)", "Inclinação (°)", "Método"],
               [[s.profundidade, s.azimute, s.inclinacao, s.metodo] for s in surveys]),
        Titulo("Log litológico"),
        Tabela(["De", "Até", "Litologia", "Alteração", "Grau", "Zona min.", "Xenól. (%)", "Indicadores", "Contacto",
                "Rec. (%)", "RQD (%)", "Descrição"],
               [[i.de, i.ate, (litos[i.lithology_id].nome if i.lithology_id in litos else None), i.alteracao,
                 i.grau_alteracao, i.zona_mineralizada, i.xenolitos_pct,
                 (i.indicadores_quais or ("Sim" if i.indicadores_visiveis else None)) if i.indicadores_visiveis
                 is not None else None,
                 {"topo_kimberlito": "Topo do kimberlito", "base_cobertura": "Base da cobertura"}.get(i.contacto),
                 i.recuperacao_pct, i.rqd_pct, i.descricao] for i in intervalos],
               larguras=[.6, .6, 1.6, 1, .8, .7, .7, 1.1, 1.1, .6, .6, 2.6]),
        Titulo("Amostras e resultados"),
        Tabela(["Amostra", "De", "Até", "Tipo", "QA/QC", "Estado", *params],
               [[a.codigo, a.de, a.ate, a.tipo, a.qaqc_tipo, a.estado, *[_teor(a, p) for p in params]]
                for a in amostras]),
    ]
    diamantes = [(r, dia.teores(db, r)) for r in db.scalars(select(DiamondResult).where(
        DiamondResult.sample_id.in_([a.id for a in amostras])))] if amostras else []
    if diamantes:
        codigos = {a.id: a for a in amostras}
        blocos += [Titulo("Resultados de diamantes"),
                   Tabela(["Amostra", "De", "Até", "Pedras", "ct", "Massa tratada (t)", "Corte inf. (mm)", "ct/100 t",
                           "ct/m³", "Maior pedra (ct)"],
                          [[codigos[r.sample_id].codigo, codigos[r.sample_id].de, codigos[r.sample_id].ate,
                            r.numero_pedras, r.peso_total_ct, t["massa_tratada_t"], t["corte_inferior_mm"],
                            t["teor_ct_100t"], t["teor_ct_m3"], r.maior_pedra_ct] for r, t in diamantes])]
    return Documento(titulo=f"Ficha do furo {furo.codigo}", cabecalho=[
        ("Projecto", projeto.codigo if projeto else "—"), ("Furo", furo.codigo), ("Estado", furo.estado)],
        blocos=blocos)


# ---------------------------------------------------------------- F6-06 dupla apresentação
def _par_classificacao(db: Session, company_id: str, e: ResourceEstimate) -> dict:
    """Categoria GKZ e categoria JORC/SAMREC da estimativa; o que faltar sai como sugestão (F5-14)."""
    atribuidas = {}
    for m, c in ((e.metodologia, e.categoria), (e.metodologia_secundaria, e.categoria_secundaria)):
        if m and c:
            atribuidas[met.familia(m)] = {"metodologia": m, "categoria": c, "sugerida": False}
    for alvo, origem in (("GKZ", "JORC"), ("JORC", "GKZ")):
        if alvo not in atribuidas and origem in atribuidas:
            o = atribuidas[origem]
            sug = met.sugerir_correspondencia(db, company_id, o["metodologia"], o["categoria"], alvo)
            if sug:
                atribuidas[alvo] = {"metodologia": alvo, "categoria": sug[0]["categoria"], "sugerida": True}
    return atribuidas


def dupla_apresentacao(db: Session, company_id: str, projeto: Project) -> dict:
    estimativas = [e for e in db.scalars(select(ResourceEstimate).where(
        ResourceEstimate.company_id == company_id, ResourceEstimate.project_id == projeto.id)
        .order_by(ResourceEstimate.nome)) if e.estado != "rejeitado"]
    linhas = []
    totais = {"GKZ": defaultdict(lambda: defaultdict(float)), "JORC": defaultdict(lambda: defaultdict(float))}
    for e in estimativas:
        par = _par_classificacao(db, company_id, e)
        unidade = e.unidade_metal
        linha = {"id": e.id, "estimativa": e.nome, "dominio": e.dominio, "estado": e.estado,
                 "gkz": par.get("GKZ"), "jorc": par.get("JORC"), "volume_m3": e.volume_m3, "densidade": e.densidade,
                 "tonelagem": e.tonelagem, "teor_medio": e.teor_medio, "unidade_teor": e.unidade_teor,
                 "contido": e.metal_contido, "unidade_contido": unidade, "valor_usd": e.valor_usd_total}
        linhas.append(linha)
        for familia_, chave in (("GKZ", "gkz"), ("JORC", "jorc")):
            c = (linha[chave] or {}).get("categoria") or "Sem categoria"
            t = totais[familia_][(c, unidade or "")]
            t["volume_m3"] += e.volume_m3 or 0
            t["tonelagem"] += e.tonelagem or 0
            t["contido"] += e.metal_contido or 0
            t["valor_usd"] += e.valor_usd_total or 0
            t["estimativas"] += 1

    def _ordem(familia_: str):
        ordem = {c: i for i, c in enumerate(met.categorias(db, company_id, familia_))}
        return lambda item: (ordem.get(item[0][0], 99), item[0][1])

    resumo = {f: [{"categoria": c, "unidade_contido": u or None, **{k: round(v, 2) for k, v in t.items()}}
                  for (c, u), t in sorted(totais[f].items(), key=_ordem(f))] for f in totais}
    return {"projecto": projeto.nome, "metodologia": projeto.metodologia,
            "metodologia_secundaria": projeto.metodologia_secundaria, "linhas": linhas, "por_categoria": resumo,
            "nota": "Volumes, toneladas, teores e quilates são os mesmos nas duas colunas. Uma categoria marcada "
                    "«sugerida» vem da tabela de correspondências e ainda não foi atribuída pela Pessoa Competente "
                    "ou pela comissão de reservas (F5-14)."}


def _cat(par: dict | None) -> str | None:
    if not par:
        return None
    return f"{par['categoria']} (sugerida)" if par["sugerida"] else par["categoria"]


def dupla_apresentacao_documento(rel: dict, projeto: Project) -> Documento:
    nome_jorc = next((m for m in (projeto.metodologia, projeto.metodologia_secundaria)
                      if met.familia(m) == "JORC"), "JORC/SAMREC")
    linhas = [[l["estimativa"], l["dominio"], _cat(l["gkz"]), _cat(l["jorc"]), l["volume_m3"], l["tonelagem"],
               f"{numero(l['teor_medio'])} {l['unidade_teor'] or ''}".strip() if l["teor_medio"] is not None else None,
               f"{numero(l['contido'])} {l['unidade_contido'] or ''}".strip() if l["contido"] is not None else None,
               l["valor_usd"]] for l in rel["linhas"]]
    blocos = [Titulo("Quadro de recursos — dupla apresentação"),
              Tabela(["Estimativa", "Domínio", "GKZ", nome_jorc, "Volume (m³)", "Tonelagem (t)", "Teor médio",
                      "Contido", "Valor (USD)"], linhas, larguras=[1.6, 1, 1, 1.2, 1, 1, 1, 1, 1])]
    for f, rotulo in (("GKZ", "GKZ"), ("JORC", nome_jorc)):
        blocos += [Titulo(f"Totais por categoria — {rotulo}", 2),
                   Tabela(["Categoria", "Estimativas", "Volume (m³)", "Tonelagem (t)", "Contido", "Valor (USD)"],
                          [[t["categoria"], int(t["estimativas"]), t["volume_m3"], t["tonelagem"],
                            f"{numero(t['contido'])} {t['unidade_contido'] or ''}".strip(), t["valor_usd"]]
                           for t in rel["por_categoria"][f]])]
    blocos.append(Texto(rel["nota"], italico=True))
    return Documento(titulo=f"Recursos — dupla apresentação ({projeto.codigo})",
                     cabecalho=[("Projecto", projeto.nome),
                                ("Metodologias", " + ".join(m for m in (projeto.metodologia,
                                                                         projeto.metodologia_secundaria) if m) or "—")],
                     blocos=blocos)


# ---------------------------------------------------------------- F6-07 relatório russo (GKZ)
def _condicionantes(db: Session, company_id: str, projeto: Project) -> list[list]:
    catalogo = {c.codigo: c for c in itens(db, company_id, "condicionante", so_activos=False)}
    linhas = []
    for codigo, valor in (projeto.condicionantes or {}).items():
        item = catalogo.get(codigo)
        unidade = (item.atributos or {}).get("unidade") if item else None
        linhas.append([item.nome if item else codigo, valor, unidade])
    return linhas


def reservas_gkz_documento(db: Session, company_id: str, projeto: Project) -> Documento:
    estimativas = [e for e in db.scalars(select(ResourceEstimate).where(
        ResourceEstimate.company_id == company_id, ResourceEstimate.project_id == projeto.id)
        .order_by(ResourceEstimate.dominio, ResourceEstimate.nome)) if e.estado != "rejeitado"]
    blocos_gkz = []
    for e in estimativas:
        par = _par_classificacao(db, company_id, e).get("GKZ")
        if par:
            blocos_gkz.append((e, par))
    if not blocos_gkz:
        raise ValueError("Nenhuma estimativa do projecto tem categoria GKZ (atribuída ou sugerida)")
    linhas, totais = [], defaultdict(lambda: defaultdict(float))
    for e, par in blocos_gkz:
        u = e.unidade_metal or ""
        linhas.append([e.dominio or e.nome, e.nome, _cat(par), e.volume_m3, e.densidade, e.tonelagem,
                       f"{numero(e.teor_medio)} {e.unidade_teor or ''}".strip() if e.teor_medio is not None else None,
                       f"{numero(e.metal_contido)} {u}".strip() if e.metal_contido is not None else None, e.teor_corte])
        t = totais[(par["categoria"], u)]
        t["volume"] += e.volume_m3 or 0
        t["tonelagem"] += e.tonelagem or 0
        t["contido"] += e.metal_contido or 0
    ordem = {c: i for i, c in enumerate(met.categorias(db, company_id, "GKZ"))}
    resumo = [[c, round(t["volume"], 2), round(t["tonelagem"], 2), f"{numero(t['contido'])} {u}".strip()]
              for (c, u), t in sorted(totais.items(), key=lambda i: (ordem.get(i[0][0], 99), i[0][1]))]
    condicionantes = _condicionantes(db, company_id, projeto)
    blocos = [
        Titulo("1. Dados do jazigo"),
        Tabela(["Campo", "Valor"], [["Projecto", f"{projeto.codigo} — {projeto.nome}"],
                                    ["Grupo de complexidade geológica", projeto.grupo_complexidade],
                                    ["Fase actual", projeto.fase_codigo],
                                    ["Concessão / título", " · ".join(v for v in (projeto.concessao,
                                                                                  projeto.titulo_numero) if v) or None]],
               larguras=[1, 3]),
        Titulo("2. Condicionantes aprovadas (кондиции)"),
        Tabela(["Condicionante", "Valor", "Unidade"], condicionantes) if condicionantes
        else Texto("Sem condicionantes registadas no projecto.", italico=True),
        Titulo("3. Cálculo por bloco e categoria"),
        Tabela(["Bloco / domínio", "Estimativa", "Categoria", "Volume (m³)", "Densidade (t/m³)", "Tonelagem (t)",
                "Teor médio", "Contido", "Teor de corte"], linhas, larguras=[1.2, 1.4, 1, 1, .8, 1, 1, 1, .8]),
        Titulo("4. Resumo por categoria"),
        Tabela(["Categoria", "Volume (m³)", "Tonelagem (t)", "Contido"], resumo),
        Texto("Categorias marcadas «sugerida» vêm da tabela de correspondências e têm de ser aprovadas pela "
              "comissão de reservas (F5-14).", italico=True),
    ]
    return Documento(titulo=f"Relatório de cálculo de reservas (GKZ) — {projeto.codigo}",
                     cabecalho=[("Projecto", projeto.nome), ("Grupo de complexidade", projeto.grupo_complexidade or "—")],
                     blocos=blocos)


# ---------------------------------------------------------------- F6-08 declaração JORC/SAMREC
def _pessoa_competente(est: ResourceEstimate, projeto: Project) -> dict:
    return est.pessoa_competente or projeto.pessoa_competente or {}


def declaracao_documento(db: Session, company_id: str, projeto: Project, est: ResourceEstimate,
                         norma: str | None = None) -> Documento:
    from app.services import table1 as t1

    par = _par_classificacao(db, company_id, est).get("JORC")
    norma = norma or (par["metodologia"] if par and par["metodologia"] in t1.NORMAS else t1.norma_por_omissao(est))
    if norma not in t1.NORMAS:
        raise ValueError("Norma da declaração: JORC ou SAMREC")
    pc = _pessoa_competente(est, projeto)
    edicao = est.edicao_codigo or projeto.edicao_codigo
    edicoes = {c.codigo: c.nome for c in itens(db, company_id, "edicao_codigo", so_activos=False)}
    edicao_nome = edicoes.get(edicao, edicao) if edicao else norma
    # declaração do projecto: todas as estimativas da mesma norma, agrupadas por categoria
    estimativas = [e for e in db.scalars(select(ResourceEstimate).where(
        ResourceEstimate.company_id == company_id, ResourceEstimate.project_id == projeto.id))
        if e.estado != "rejeitado"]
    quadro = []
    for e in estimativas:
        p = _par_classificacao(db, company_id, e).get("JORC")
        if not p or (e.id != est.id and e.data_referencia != est.data_referencia):
            continue
        quadro.append([_cat(p), e.dominio or e.nome, e.tonelagem,
                       f"{numero(e.teor_medio)} {e.unidade_teor or ''}".strip() if e.teor_medio is not None else None,
                       f"{numero(e.metal_contido)} {e.unidade_metal or ''}".strip() if e.metal_contido is not None else None,
                       e.corte_inferior_mm if e.unidade_metal == "ct" else e.teor_corte, e.valor_usd_total])
    ordem = {c: i for i, c in enumerate(met.categorias(db, company_id, "JORC"))}
    quadro.sort(key=lambda l: (-ordem.get(str(l[0]).replace(" (sugerida)", ""), -1), str(l[1])))
    nome_pc = pc.get("nome") or "[nome da Pessoa Competente]"
    organismo = pc.get("organismo") or "[organismo profissional]"
    membro = pc.get("numero_membro") or "[n.º de membro]"
    declaracao_pc = (
        f"A informação deste relatório relativa a Recursos Minerais baseia-se em informação compilada por "
        f"{nome_pc}, membro de {organismo} (n.º {membro}). {nome_pc} tem experiência suficiente e relevante para o "
        f"estilo de mineralização e tipo de depósito em consideração e para a actividade que realiza, para se "
        f"qualificar como Pessoa Competente segundo o {edicao_nome}. {nome_pc} consente a inclusão neste relatório "
        f"das matérias baseadas na sua informação, na forma e no contexto em que aparecem.")
    blocos = [
        Titulo("1. Declaração de Recursos Minerais"),
        Texto(f"Data de referência: {_data(est.data_referencia) or '—'}. Código de reporte: {edicao_nome}."),
        Tabela(["Categoria", "Domínio", "Tonelagem (t)", "Teor médio", "Contido",
                "Corte (mm)" if est.unidade_metal == "ct" else "Teor de corte", "Valor (USD)"], quadro,
               larguras=[1.2, 1.4, 1, 1, 1, .8, 1]),
        Texto("Os totais podem não somar por arredondamento. Recursos Inferidos têm um nível de confiança inferior "
              "e não podem ser convertidos em Reservas de Minério.", italico=True),
        Titulo("2. Declaração da Pessoa Competente"),
        Texto(declaracao_pc),
        Tabela(["Nome", "Organismo profissional", "N.º de membro", "Assinatura", "Data"],
               [[nome_pc, organismo, membro, "", ""]]),
    ]
    if not pc.get("nome"):
        blocos.append(Texto("Atenção: a Pessoa Competente não está registada na estimativa nem no projecto (F5-10).",
                            italico=True))
    if est.classificacao_por:
        blocos.append(Texto(f"Classificação atribuída por {_nome_utilizador(db, est.classificacao_por) or '—'} em "
                            f"{est.classificacao_em.strftime('%d/%m/%Y') if est.classificacao_em else '—'}: "
                            f"{est.classificacao_justificacao or 'sem justificação'}.", italico=True))
    # anexo: Table 1 (F5-19)
    rel = t1.avaliar(db, est, norma)
    blocos += [Quebra(), Titulo(f"Anexo — Table 1 ({norma})")]
    for s in rel["seccoes"]:
        blocos += [Titulo(s["titulo"], 2), Texto(f"Dados de: {s['fonte']}", italico=True),
                   Tabela(["Critério", "Dados da plataforma", "Estado", "Comentário"],
                          [[l["criterio"], l["dados"], t1._rotulo(l), l["comentario"]] for l in s["criterios"]],
                          larguras=[1.2, 2.4, .7, 1.4])]
    blocos.append(Titulo("Lacunas a resolver antes do reporte", 2))
    blocos.append(Tabela(["Secção", "Critério", "Estado", "Detalhe"],
                         [[l["seccao"], l["criterio"], t1.ROTULOS_ESTADO.get(l["estado"]), l["detalhe"]]
                          for l in rel["lacunas"]], larguras=[1.2, 1.2, .7, 2.6])
                  if rel["lacunas"] else Texto("Sem lacunas."))
    return Documento(titulo=f"Declaração de Recursos Minerais ({norma}) — {projeto.nome}",
                     cabecalho=[("Projecto", projeto.codigo), ("Estimativa", est.nome),
                                ("Data de referência", _data(est.data_referencia) or "—")],
                     blocos=blocos)
