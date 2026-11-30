"""Fase 5 — módulo de avaliação «Table 1» (§5B.E, F5-18 a F5-20).

Checklist por estimativa. Cada critério tem um texto preenchido automaticamente a partir dos dados da
plataforma (sempre que possível) e um estado sugerido; o utilizador confirma o estado
(cumpre / parcial / não cumpre / não aplicável) e escreve o comentário. A saída (F5-19) é um relatório
em PDF ou Word com o estado de cada critério e a lista de lacunas a resolver antes do reporte.

A versão SAMREC (F5-20) usa os mesmos critérios organizados nas secções da Table 1 do SAMREC.
"""
from __future__ import annotations

import io
from collections import Counter
from datetime import datetime
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AssayResult, DiamondResult, DrillHole, DrillInterval, GeologicalModel, IndicatorMineral, Laboratory,
    PlantProcessing, Project, ResourceEstimate, Sample, Target, User,
)
from app.services import diamantes, metodologias, qaqc

ESTADOS = ("cumpre", "parcial", "nao_cumpre", "nao_aplicavel")
ROTULOS_ESTADO = {"cumpre": "Cumpre", "parcial": "Parcial", "nao_cumpre": "Não cumpre",
                  "nao_aplicavel": "Não aplicável", None: "Por avaliar"}
NORMAS = ("JORC", "SAMREC")


# ---------------------------------------------------------------- dados da plataforma
class Contexto:
    """Reúne uma vez os dados do projecto/estimativa usados pelos critérios."""

    def __init__(self, db: Session, est: ResourceEstimate):
        self.db, self.est = db, est
        self.projeto = db.get(Project, est.project_id)
        cid, pid = est.company_id, est.project_id
        self.diamante = (self.projeto.tipo_commodity or "") == "diamante" or est.unidade_metal == "ct"
        self.furos = list(db.scalars(select(DrillHole).where(
            DrillHole.company_id == cid, DrillHole.project_id == pid, DrillHole.eliminado_em.is_(None))))
        self.executados = [f for f in self.furos if f.estado != "planeado"]
        ids_furos = [f.id for f in self.furos]
        self.intervalos = list(db.scalars(select(DrillInterval).where(DrillInterval.drill_hole_id.in_(ids_furos)))) \
            if ids_furos else []
        self.amostras = list(db.scalars(select(Sample).where(
            Sample.company_id == cid, Sample.project_id == pid, Sample.eliminado_em.is_(None))))
        ids = [a.id for a in self.amostras]
        self.resultados = list(db.scalars(select(AssayResult).where(
            AssayResult.sample_id.in_(ids), AssayResult.estado != "rejeitado"))) if ids else []
        self.diamantes = list(db.scalars(select(DiamondResult).where(DiamondResult.sample_id.in_(ids)))) if ids else []
        self.processamentos = list(db.scalars(select(PlantProcessing).where(PlantProcessing.sample_id.in_(ids)))) \
            if ids else []
        self.indicadores = db.scalar(select(func.count()).select_from(IndicatorMineral).where(
            IndicatorMineral.sample_id.in_(ids))) if ids else 0
        self.alvos = list(db.scalars(select(Target).where(
            Target.company_id == cid, Target.project_id == pid, Target.eliminado_em.is_(None))))
        self.lotes = qaqc.analisar(db, cid, pid)
        self.qaqc = metodologias.estado_qaqc(db, cid, pid, est.target_id)
        self.malha = metodologias.espacamento_real(db, cid, pid, est.target_id)
        self.modelo = db.get(GeologicalModel, est.model_id) if est.model_id else None
        labs = {r.laboratory_id for r in self.resultados}
        self.laboratorios = [l.nome for l in db.scalars(select(Laboratory).where(Laboratory.id.in_(labs)))] if labs else []
        self.resumo_diamantes = diamantes.resumo_projecto(db, cid, pid) if self.diamante else None


Auto = Callable[[Contexto], tuple[str, str | None]]


def _maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]


def _rotulo(linha: dict) -> str:
    estado = linha["estado"] or linha["estado_sugerido"]
    if estado is None:
        return "Por avaliar"
    return ROTULOS_ESTADO[estado] + ("" if linha["confirmado"] else " (sugerido)")


def _n(v, casas=1) -> str:
    return f"{v:,.{casas}f}".replace(",", " ").replace(".", ",") if v is not None else "—"


# ---------------------------------------------------------------- critérios automáticos
def _perfuracao(c: Contexto):
    if not c.executados:
        return "Sem furos executados registados.", "nao_cumpre"
    tipos = Counter(f.tipo for f in c.executados)
    metros = sum(f.profundidade_final or 0 for f in c.executados)
    return (f"{len(c.executados)} furos executados ({', '.join(f'{n} {t}' for t, n in tipos.items())}); "
            f"{_n(metros, 0)} m perfurados."), "cumpre"


def _amostragem(c: Contexto):
    if not c.amostras:
        return "Sem amostras registadas.", "nao_cumpre"
    tipos = Counter(a.tipo for a in c.amostras if a.qaqc_tipo == "normal")
    return f"{sum(tipos.values())} amostras: " + ", ".join(f"{n} {t}" for t, n in tipos.most_common()) + ".", "cumpre"


def _recuperacao(c: Contexto):
    recs = [i.recuperacao_pct for i in c.intervalos if i.recuperacao_pct is not None]
    if not recs:
        return "Recuperação não registada nos intervalos.", "nao_cumpre" if c.intervalos else None
    media = sum(recs) / len(recs)
    baixos = sum(1 for r in recs if r < 85)
    return (f"Recuperação média {_n(media)} % em {len(recs)} intervalos; {baixos} abaixo de 85 %.",
            "cumpre" if media >= 90 and baixos / len(recs) < 0.1 else "parcial")


def _logging(c: Contexto):
    if not c.intervalos:
        return "Sem intervalos descritos.", "nao_cumpre"
    com_lito = sum(1 for i in c.intervalos if i.lithology_id)
    furos_com = len({i.drill_hole_id for i in c.intervalos})
    estado = "cumpre" if com_lito == len(c.intervalos) and furos_com >= len(c.executados) else "parcial"
    return (f"{len(c.intervalos)} intervalos descritos em {furos_com} de {len(c.executados)} furos executados; "
            f"{com_lito} com litologia do catálogo."), estado


def _preparacao(c: Contexto):
    massas = sum(1 for a in c.amostras if a.massa_seca_kg or a.peso_kg)
    custodia = sum(1 for a in c.amostras if a.custodia)
    if not c.amostras:
        return "Sem amostras.", "nao_cumpre"
    return (f"{massas} de {len(c.amostras)} amostras com massa registada; {custodia} com cadeia de custódia. "
            "Descrever o protocolo de preparação no comentário."), "parcial"


def _qaqc(c: Contexto):
    p = sum(len(l["padroes"]) for l in c.lotes)
    b = sum(len(l["brancos"]) for l in c.lotes)
    d = sum(len(l["duplicados"]) for l in c.lotes)
    falhas = sum(l["falhas"] for l in c.lotes)
    texto = (f"{p} padrões, {b} brancos e {d} duplicados em {len(c.lotes)} lote(s); {falhas} falha(s). "
             f"Laboratórios: {', '.join(c.laboratorios) or '—'}. ")
    if c.qaqc["aprovado"]:
        return texto + "Todos os lotes com amostras analisadas estão aprovados.", "cumpre"
    return texto + _maiuscula(metodologias.mensagem_qaqc(c.qaqc)) + ".", "nao_cumpre" if not (p or b or d) else "parcial"


def _verificacao(c: Contexto):
    validados = sum(1 for r in c.resultados if r.estado == "validado")
    if not c.resultados:
        return "Sem resultados de laboratório.", "nao_aplicavel" if c.diamante else "nao_cumpre"
    return f"{validados} de {len(c.resultados)} resultados validados na plataforma.", \
        "cumpre" if validados == len(c.resultados) else "parcial"


def _localizacao(c: Contexto):
    if not c.executados:
        return "Sem furos executados.", "nao_cumpre"
    coords = sum(1 for f in c.executados if (f.latitude is not None) or (f.x is not None))
    metodos = Counter(f.metodo_levantamento or "não indicado" for f in c.executados)
    sistemas = {f.sistema_coordenadas for f in c.executados if f.sistema_coordenadas}
    estado = "cumpre" if coords == len(c.executados) and "não indicado" not in metodos else "parcial"
    return (f"{coords} de {len(c.executados)} furos com coordenadas; sistema(s): {', '.join(sorted(sistemas)) or '—'}; "
            f"levantamento: {', '.join(f'{n} {m}' for m, n in metodos.items())}."), estado


def _espacamento(c: Contexto):
    m = c.malha
    if m["espacamento_m"] is None:
        return "Furos insuficientes com coordenadas para medir a malha.", "nao_cumpre"
    texto = f"Espaçamento real (vizinho mais próximo, mediana) ≈ {_n(m['espacamento_m'], 0)} m em {m['furos']} furos."
    alertas = [a for a in metodologias.alertas_estimativa(c.db, c.est, c.projeto) if a["codigo"] == "F5-17-MALHA"]
    if alertas:
        return texto + " " + alertas[0]["mensagem"], "nao_cumpre" if alertas[0]["nivel"] == "erro" else "parcial"
    return texto, "cumpre"


def _orientacao(c: Contexto):
    com = sum(1 for f in c.executados if f.azimute is not None and f.inclinacao is not None)
    if not c.executados:
        return "Sem furos.", None
    return f"{com} de {len(c.executados)} furos com azimute e inclinação.", "parcial" if com else "nao_cumpre"


def _seguranca(c: Contexto):
    custodia = sum(1 for a in c.amostras if a.custodia)
    return f"{custodia} amostra(s) com cadeia de custódia registada.", "cumpre" if custodia else "parcial"


def _titularidade(c: Contexto):
    p = c.projeto
    texto = (f"Projecto {p.codigo} — {p.nome}; concessão {p.concessao or '—'}; {p.provincia or '—'}, {p.pais}; "
             f"área {_n(p.area_km2, 2)} km².")
    return texto, "parcial" if p.concessao else "nao_cumpre"


def _geologia(c: Contexto):
    return (f"{len(c.alvos)} alvo(s) registado(s); litologias descritas em {len(c.intervalos)} intervalos. "
            "Descrever o contexto geológico no comentário."), "parcial"


def _info_furos(c: Contexto):
    completos = sum(1 for f in c.executados if (f.latitude is not None or f.x is not None)
                    and f.z is not None and f.profundidade_final)
    if not c.executados:
        return "Sem furos.", "nao_cumpre"
    return f"{completos} de {len(c.executados)} furos com coordenadas, cota e profundidade final.", \
        "cumpre" if completos == len(c.executados) else "parcial"


def _base_dados(c: Contexto):
    return ("Dados registados uma só vez na plataforma, com auditoria de alterações e validação de resultados. "
            f"{len(c.resultados)} resultados de laboratório; {len(c.diamantes)} resultados de diamantes."), "cumpre"


def _interpretacao(c: Contexto):
    if c.modelo is None:
        return "Estimativa sem modelo geológico associado.", "nao_cumpre"
    return f"Modelo «{c.modelo.nome}» (v{c.modelo.versao_actual}, estado {c.modelo.estado}).", \
        "cumpre" if c.modelo.estado in ("validado", "aprovado") else "parcial"


def _dimensoes(c: Contexto):
    e = c.est
    return f"Domínio {e.dominio or '—'}; volume {_n(e.volume_m3, 0)} m³.", "parcial" if e.volume_m3 else "nao_cumpre"


def _tecnica(c: Contexto):
    return f"Método de estimativa: {c.est.metodo}.", "parcial"


def _densidade(c: Contexto):
    e = c.est
    if e.densidade is None:
        return "Densidade não indicada.", "nao_cumpre"
    medidas = [a.densidade_aparente for a in c.amostras if a.densidade_aparente]
    texto = f"Densidade usada {e.densidade:g} t/m³"
    if medidas:
        texto += f"; {len(medidas)} medições nas amostras (média {_n(sum(medidas) / len(medidas), 2)} t/m³)"
    return texto + ".", "cumpre" if medidas and not e.avisos else "parcial"


def _corte(c: Contexto):
    e = c.est
    if c.diamante:
        if not e.corte_inferior_mm:
            return "Corte inferior não indicado.", "nao_cumpre"
        return f"Corte inferior {e.corte_inferior_mm:g} mm.", "cumpre"
    if e.teor_corte is None:
        return "Teor de corte não indicado.", "nao_cumpre"
    return f"Teor de corte {e.teor_corte:g} {e.unidade_teor}; teor médio {e.teor_medio if e.teor_medio is not None else '—'}.", \
        "cumpre"


def _classificacao(c: Contexto):
    e = c.est
    if not e.categoria:
        return "Estimativa sem categoria atribuída.", "nao_cumpre"
    quem = c.db.get(User, e.classificacao_por) if e.classificacao_por else None
    texto = (f"{e.metodologia or '—'}: {e.categoria}"
             + (f"; {e.metodologia_secundaria}: {e.categoria_secundaria}" if e.categoria_secundaria else "")
             + (f". Atribuída por {quem.nome}" if quem else "")
             + (f" em {e.classificacao_em:%d/%m/%Y}" if e.classificacao_em else "")
             + (f" — {e.classificacao_justificacao}" if e.classificacao_justificacao else "") + ".")
    erros = [a for a in metodologias.alertas_estimativa(c.db, e, c.projeto) if a["nivel"] == "erro"]
    return texto + ("" if not erros else " Alertas: " + " ".join(a["mensagem"] for a in erros)), \
        "nao_cumpre" if erros else "cumpre"


def _auditorias(c: Contexto):
    e = c.est
    if e.validado_em:
        return f"Estimativa validada em {e.validado_em:%d/%m/%Y}.", "parcial"
    return "Sem revisão/validação registada.", "nao_cumpre"


def _pessoa_competente(c: Contexto):
    pc = c.est.pessoa_competente or (c.projeto.pessoa_competente or {})
    if not pc.get("nome"):
        return "Pessoa Competente não indicada.", "nao_cumpre"
    return f"{pc.get('nome')} — {pc.get('organismo') or '—'}, nº {pc.get('numero_membro') or '—'}; " \
           f"código {c.est.edicao_codigo or c.projeto.edicao_codigo or '—'}.", \
        "cumpre" if pc.get("organismo") and pc.get("numero_membro") else "parcial"


def _fase_posterior(c: Contexto):
    return "Reservas de Minério: fase posterior (factores modificadores ainda não modelados na plataforma).", \
        "nao_aplicavel"


def _so_diamantes(fn: Auto) -> Auto:
    def envolvido(c: Contexto):
        if not c.diamante:
            return "Projecto sem camada de diamantes.", "nao_aplicavel"
        return fn(c)
    return envolvido


def _ind_mineralogicos(c: Contexto):
    return f"{c.indicadores} registo(s) de minerais indicadores.", "cumpre" if c.indicadores else "parcial"


def _volumetrica(c: Contexto):
    bulk = [a for a in c.amostras if a.tipo in ("volumetrica", "mini_bulk")]
    vol = sum(a.volume_m3 or 0 for a in bulk)
    tratadas = sum(p.massa_tratada_t or 0 for p in c.processamentos)
    return f"{len(bulk)} amostras volumétricas ({_n(vol, 1)} m³); {_n(tratadas, 1)} t tratadas na lavaria.", \
        "cumpre" if bulk and tratadas else "nao_cumpre"


def _cortes_processamento(c: Contexto):
    cortes = {(p.corte_inferior_mm, p.corte_superior_mm) for p in c.processamentos}
    metodos = Counter(p.metodo_concentracao or "—" for p in c.processamentos)
    if not c.processamentos:
        return "Sem processamento em lavaria.", "nao_cumpre"
    avisos = (c.resumo_diamantes or {}).get("avisos") or []
    pares = ", ".join(f"{a if a else '—'}/{b if b else '—'}" for a, b in sorted(cortes, key=str))
    texto = f"Cortes (inf./sup., mm): {pares}; concentração: " + ", ".join(f"{n} {m}" for m, n in metodos.items()) + "."
    return texto + (" " + " ".join(avisos) if avisos else ""), "parcial" if avisos else "cumpre"


def _quilates(c: Contexto):
    ct = sum(r.peso_total_ct for r in c.diamantes)
    pedras = sum(r.numero_pedras for r in c.diamantes)
    grupos = (c.resumo_diamantes or {}).get("por_corte") or []
    teores = "; ".join(f"corte {g['corte_inferior_mm']:g} mm: {g['teor_medio_ct_100t']} ct/100 t"
                       for g in grupos if g.get("corte_inferior_mm") and g.get("teor_medio_ct_100t") is not None)
    return f"{pedras} pedras, {_n(ct, 2)} ct recuperados. {teores}".strip(), "cumpre" if c.diamantes else "nao_cumpre"


def _teor_recurso(c: Contexto):
    e = c.est
    if e.teor_medio is None:
        return "Teor médio da estimativa não indicado.", "nao_cumpre"
    return (f"{e.teor_medio:g} {e.unidade_teor}; {_n(e.quilates, 0)} ct contidos; "
            f"corte inferior {e.corte_inferior_mm or '—'} mm."), "cumpre" if e.corte_inferior_mm else "parcial"


def _avaliacao_parcelas(c: Contexto):
    e = c.est
    if e.valor_usd_ct is None:
        return "Valor médio (USD/ct) não indicado.", "nao_cumpre"
    return (f"{e.valor_usd_ct:g} USD/ct; valor in situ {_n(e.valor_usd_t, 2)} USD/t e "
            f"{_n(e.valor_usd_total, 0)} USD."), "parcial"


def _manual(texto: str) -> Auto:
    return lambda c: (texto, None)


# código → (nome, função)
CRITERIOS: dict[str, tuple[str, Auto]] = {
    "amostragem": ("Técnicas de amostragem", _amostragem),
    "perfuracao": ("Técnicas de perfuração", _perfuracao),
    "recuperacao": ("Recuperação das amostras de perfuração", _recuperacao),
    "logging": ("Descrição (logging)", _logging),
    "preparacao": ("Subamostragem e preparação", _preparacao),
    "qaqc": ("Qualidade dos dados de ensaio e testes laboratoriais (QA/QC)", _qaqc),
    "verificacao": ("Verificação da amostragem e dos ensaios", _verificacao),
    "localizacao": ("Localização dos pontos de dados", _localizacao),
    "espacamento": ("Espaçamento e distribuição dos dados", _espacamento),
    "orientacao": ("Orientação dos dados em relação à estrutura geológica", _orientacao),
    "seguranca": ("Segurança das amostras", _seguranca),
    "auditorias_amostragem": ("Auditorias ou revisões da amostragem", _manual("Indicar auditorias externas, se houver.")),
    "titularidade": ("Concessão mineira e titularidade", _titularidade),
    "trabalhos_anteriores": ("Exploração por outras partes", _manual("Descrever trabalhos anteriores.")),
    "geologia": ("Geologia", _geologia),
    "info_furos": ("Informação dos furos", _info_furos),
    "agregacao": ("Métodos de agregação de dados", _manual("Descrever a ponderação e a composição dos intervalos.")),
    "largura": ("Relação entre largura mineralizada e comprimento interceptado", _manual("Indicar se as larguras são reais ou aparentes.")),
    "diagramas": ("Diagramas", _manual("Mapas e secções incluídos no relatório.")),
    "reporte_equilibrado": ("Reporte equilibrado", _manual("Confirmar que resultados baixos e altos são reportados.")),
    "trabalho_futuro": ("Trabalho futuro", _manual("Planeamento dos trabalhos seguintes.")),
    "base_dados": ("Integridade da base de dados", _base_dados),
    "visitas": ("Visitas ao local", _manual("Indicar data e conclusões da visita da Pessoa Competente.")),
    "interpretacao": ("Interpretação geológica", _interpretacao),
    "dimensoes": ("Dimensões", _dimensoes),
    "tecnica": ("Técnica de estimativa e modelação", _tecnica),
    "densidade": ("Densidade aparente", _densidade),
    "corte": ("Parâmetros de corte", _corte),
    "pressupostos": ("Pressupostos de exploração mineira, metalúrgicos e ambientais", _manual("RPEEE: descrever os pressupostos.")),
    "classificacao": ("Classificação", _classificacao),
    "auditorias": ("Auditorias ou revisões da estimativa", _auditorias),
    "precisao": ("Discussão da precisão / confiança relativa", _manual("Discutir a confiança da estimativa.")),
    "pessoa_competente": ("Pessoa Competente e edição do código", _pessoa_competente),
    "reservas": ("Factores modificadores, método de exploração, metalurgia, custos e receitas", _fase_posterior),
    "ind_mineralogicos": ("Indicadores mineralógicos", _so_diamantes(_ind_mineralogicos)),
    "volumetrica": ("Amostragem volumétrica", _so_diamantes(_volumetrica)),
    "processamento": ("Processamento, cortes inferior/superior e recuperação", _so_diamantes(_cortes_processamento)),
    "quilates": ("Quilates e teor das amostras", _so_diamantes(_quilates)),
    "teor_recurso": ("Teor do recurso (ct/100 t)", _so_diamantes(_teor_recurso)),
    "avaliacao": ("Avaliação de parcelas (USD/ct)", _so_diamantes(_avaliacao_parcelas)),
}

SECCOES = {
    # §5B.E — secções da Table 1 do JORC
    "JORC": [
        ("1. Técnicas de amostragem e dados", "Sondagens, Amostras, Resultados, QA/QC",
         ["amostragem", "perfuracao", "recuperacao", "logging", "preparacao", "qaqc", "verificacao",
          "localizacao", "espacamento", "orientacao", "seguranca", "auditorias_amostragem"]),
        ("2. Reporte de resultados de exploração", "Projectos, Alvos",
         ["titularidade", "trabalhos_anteriores", "geologia", "info_furos", "agregacao", "largura", "diagramas",
          "reporte_equilibrado", "trabalho_futuro"]),
        ("3. Estimativa de Recursos Minerais", "Modelos, Recursos",
         ["base_dados", "visitas", "interpretacao", "dimensoes", "tecnica", "densidade", "corte", "pressupostos",
          "classificacao", "auditorias", "precisao", "pessoa_competente"]),
        ("4. Reservas de Minério", "(fase posterior)", ["reservas"]),
        ("5. Diamantes e outras gemas", "Camada Diamantes (secção 5A)",
         ["ind_mineralogicos", "volumetrica", "processamento", "quilates", "teor_recurso", "avaliacao"]),
    ],
    # F5-20 — SAMREC: os mesmos critérios nas secções da Table 1 do SAMREC (a confirmar pela Geóloga)
    "SAMREC": [
        ("1. Esboço do projecto", "Projectos, Alvos",
         ["titularidade", "trabalhos_anteriores", "geologia", "localizacao"]),
        ("2. Aquisição de dados, técnicas de exploração e processamento", "Sondagens, Amostras, Lavaria",
         ["perfuracao", "amostragem", "recuperacao", "logging", "info_furos", "espacamento", "orientacao",
          "volumetrica", "processamento", "ind_mineralogicos"]),
        ("3. Preparação e análise de amostras", "Amostras, Resultados, QA/QC",
         ["preparacao", "qaqc", "verificacao", "seguranca"]),
        ("4. Estimativa e reporte de Recursos Minerais", "Modelos, Recursos, Diamantes",
         ["base_dados", "interpretacao", "dimensoes", "tecnica", "densidade", "corte", "quilates", "teor_recurso",
          "avaliacao", "pressupostos", "classificacao", "precisao", "agregacao", "reporte_equilibrado"]),
        ("5. Estudos técnicos e Reservas de Minério", "(fase posterior)", ["reservas"]),
        ("6. Auditorias e revisões", "Validações", ["auditorias_amostragem", "auditorias", "visitas"]),
        ("7. Pessoa Competente", "Projecto / Estimativa", ["pessoa_competente", "diagramas", "trabalho_futuro"]),
    ],
}


def norma_por_omissao(est: ResourceEstimate) -> str:
    for m in (est.metodologia, est.metodologia_secundaria):
        if m == "SAMREC":
            return "SAMREC"
    return "JORC"


def avaliar(db: Session, est: ResourceEstimate, norma: str) -> dict:
    """F5-18: checklist com os campos preenchidos a partir da plataforma e o estado por critério."""
    if norma not in NORMAS:
        raise ValueError("Norma da Table 1: JORC ou SAMREC")
    ctx = Contexto(db, est)
    guardado = ((est.table1 or {}).get(norma) or {})
    seccoes, lacunas = [], []
    contagem: Counter = Counter()
    for titulo, fonte, codigos in SECCOES[norma]:
        linhas = []
        for codigo in codigos:
            nome, funcao = CRITERIOS[codigo]
            try:
                texto, sugerido = funcao(ctx)
            except Exception as erro:  # um critério nunca derruba o relatório
                texto, sugerido = f"Não foi possível ler os dados ({erro}).", None
            g = guardado.get(codigo) or {}
            estado = g.get("estado")
            linha = {"codigo": codigo, "criterio": nome, "dados": texto, "estado_sugerido": sugerido,
                     "estado": estado, "comentario": g.get("comentario"), "confirmado": estado is not None,
                     "avaliado_por": g.get("por"), "avaliado_em": g.get("em")}
            efectivo = estado or sugerido
            contagem[efectivo or "por_avaliar"] += 1
            if efectivo in ("nao_cumpre", "parcial", None):
                lacunas.append({"seccao": titulo, "codigo": codigo, "criterio": nome,
                                "estado": efectivo, "detalhe": g.get("comentario") or texto})
            linhas.append(linha)
        seccoes.append({"titulo": titulo, "fonte": fonte, "criterios": linhas})
    return {"norma": norma, "estimativa": est.nome, "projecto": ctx.projeto.nome, "seccoes": seccoes,
            "lacunas": lacunas, "resumo": dict(contagem), "por_confirmar":
            sum(1 for s in seccoes for l in s["criterios"] if not l["confirmado"])}


def guardar(est: ResourceEstimate, norma: str, criterios: dict, utilizador_id: str) -> None:
    if norma not in NORMAS:
        raise ValueError("Norma da Table 1: JORC ou SAMREC")
    actual = dict(est.table1 or {})
    bloco = dict(actual.get(norma) or {})
    for codigo, valor in criterios.items():
        if codigo not in CRITERIOS:
            raise ValueError(f"Critério desconhecido: {codigo}")
        valor = valor or {}
        estado = valor.get("estado") or None
        if estado not in (None, *ESTADOS):
            raise ValueError(f"Estado inválido em «{CRITERIOS[codigo][0]}»: use {', '.join(ESTADOS)}")
        comentario = (valor.get("comentario") or "").strip() or None
        if estado in ("parcial", "nao_cumpre", "nao_aplicavel") and not comentario:
            raise ValueError(f"«{CRITERIOS[codigo][0]}»: escreva um comentário para o estado "
                             f"«{ROTULOS_ESTADO[estado]}»")
        if estado is None and comentario is None:
            bloco.pop(codigo, None)
            continue
        bloco[codigo] = {"estado": estado, "comentario": comentario, "por": utilizador_id,
                         "em": datetime.now().isoformat(timespec="seconds")}
    actual[norma] = bloco
    est.table1 = actual  # novo objecto: o SQLAlchemy detecta a alteração do JSON


# ---------------------------------------------------------------- saída PDF / Word (F5-19)
def _cabecalho(est: ResourceEstimate, rel: dict) -> list[tuple[str, str]]:
    return [
        ("Projecto", rel["projecto"]), ("Estimativa", est.nome),
        ("Classificação", f"{est.metodologia or '—'} {est.categoria or ''}".strip()),
        ("Data de referência", est.data_referencia.strftime("%d/%m/%Y") if est.data_referencia else "—"),
        ("Gerado em", datetime.now().strftime("%d/%m/%Y %H:%M")),
    ]


def exportar_docx(est: ResourceEstimate, rel: dict) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    estilo = doc.styles["Normal"]
    estilo.font.name = "Calibri"
    estilo.font.size = Pt(10)
    doc.add_heading(f"Table 1 — {rel['norma']}", 0)
    for rotulo, valor in _cabecalho(est, rel):
        p = doc.add_paragraph()
        p.add_run(f"{rotulo}: ").bold = True
        p.add_run(str(valor))
    for s in rel["seccoes"]:
        doc.add_heading(s["titulo"], level=1)
        doc.add_paragraph(f"Dados de: {s['fonte']}").runs[0].italic = True
        tabela = doc.add_table(rows=1, cols=4)
        tabela.style = "Light Grid Accent 1"
        for i, t in enumerate(("Critério", "Dados da plataforma", "Estado", "Comentário")):
            tabela.rows[0].cells[i].text = t
        for l in s["criterios"]:
            linha = tabela.add_row().cells
            linha[0].text = l["criterio"]
            linha[1].text = l["dados"] or ""
            linha[2].text = _rotulo(l)
            linha[3].text = l["comentario"] or ""
    doc.add_heading("Lacunas a resolver antes do reporte", level=1)
    if not rel["lacunas"]:
        doc.add_paragraph("Sem lacunas.")
    for l in rel["lacunas"]:
        p = doc.add_paragraph(style="List Bullet")
        r = p.add_run(f"{l['criterio']} ({ROTULOS_ESTADO.get(l['estado'])}): ")
        r.bold = True
        r.font.color.rgb = RGBColor(0xB4, 0x23, 0x18) if l["estado"] == "nao_cumpre" else RGBColor(0x8A, 0x5A, 0x00)
        p.add_run(l["detalhe"] or "")
    saida = io.BytesIO()
    doc.save(saida)
    return saida.getvalue()


def _fontes_pdf() -> tuple[str, str]:
    """Fonte com acentos e símbolos (m³, ≈): a Vera vem com o reportlab; sem ela usa a Helvetica."""
    import os

    import reportlab
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pasta = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
    try:
        if "Vera" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("Vera", os.path.join(pasta, "Vera.ttf")))
            pdfmetrics.registerFont(TTFont("VeraBd", os.path.join(pasta, "VeraBd.ttf")))
            pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="VeraBd", italic="Vera", boldItalic="VeraBd")
        return "Vera", "VeraBd"
    except Exception:
        return "Helvetica", "Helvetica-Bold"


def exportar_pdf(est: ResourceEstimate, rel: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    fonte, negrito = _fontes_pdf()
    estilos = getSampleStyleSheet()
    for nome in ("BodyText", "Title", "Heading2"):
        estilos[nome].fontName = negrito if nome != "BodyText" else fonte
    normal = estilos["BodyText"]
    normal.fontSize, normal.leading = 8.5, 10.5
    from reportlab.lib.styles import ParagraphStyle
    cabecalho = ParagraphStyle("cab", parent=normal, fontName=negrito, textColor=colors.white)
    saida = io.BytesIO()
    doc = SimpleDocTemplate(saida, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=f"Table 1 {rel['norma']} — {est.nome}")
    cores = {"cumpre": colors.HexColor("#DCEFE3"), "parcial": colors.HexColor("#FBEFD5"),
             "nao_cumpre": colors.HexColor("#F7DAD6"), "nao_aplicavel": colors.HexColor("#ECECEC")}
    p = lambda t: Paragraph(escape(str(t or "")), normal)  # noqa: E731
    corpo = [Paragraph(f"Table 1 — {rel['norma']}", estilos["Title"])]
    corpo.append(Paragraph(" · ".join(f"<b>{escape(r)}</b>: {escape(str(v))}" for r, v in _cabecalho(est, rel)), normal))
    for s in rel["seccoes"]:
        corpo += [Spacer(1, 6 * mm), Paragraph(escape(s["titulo"]), estilos["Heading2"]),
                  Paragraph(f"<i>Dados de: {escape(s['fonte'])}</i>", normal), Spacer(1, 2 * mm)]
        linhas = [[Paragraph(t, cabecalho) for t in ("Critério", "Dados da plataforma", "Estado", "Comentário")]]
        estilo = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3D33")),
                  ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        for i, l in enumerate(s["criterios"], start=1):
            estado = l["estado"] or l["estado_sugerido"]
            linhas.append([p(l["criterio"]), p(l["dados"]), p(_rotulo(l)), p(l["comentario"])])
            if estado in cores:
                estilo.append(("BACKGROUND", (2, i), (2, i), cores[estado]))
        tabela = Table(linhas, colWidths=[60 * mm, 110 * mm, 30 * mm, 69 * mm], repeatRows=1)
        tabela.setStyle(TableStyle(estilo))
        corpo.append(tabela)
    corpo += [Spacer(1, 6 * mm), Paragraph("Lacunas a resolver antes do reporte", estilos["Heading2"])]
    if not rel["lacunas"]:
        corpo.append(p("Sem lacunas."))
    for l in rel["lacunas"]:
        corpo.append(Paragraph(f"• <b>{escape(l['criterio'])}</b> ({escape(ROTULOS_ESTADO.get(l['estado']) or '')}): "
                               f"{escape(l['detalhe'] or '')}", normal))
    doc.build(corpo)
    return saida.getvalue()
