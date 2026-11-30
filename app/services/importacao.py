"""Importação de CSV/XLSX com pré-visualização, aliases e erros por linha.

A importação é atómica: se existir pelo menos um erro de validação, nada é gravado.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any

from fastapi import HTTPException
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.common import normalizar
from app.deps import Contexto
from app.models import (
    AssayResult, CatalogItem, DiamondResult, DrillHole, DrillSurvey, ImportLog, IndicatorMineral, Laboratory,
    Lithology, PlantProcessing, Project, Sample, Target, agora,
)
from app.services import localizacao
from app.services.amostras import validar as validar_amostra
from app.services.catalogos import resolver_parametro
from app.schemas import (
    AmostraCriar, ErroImportacao, FuroCriar, ImportacaoSaida, LitologiaCriar, ResultadoCriar,
)
from app.services.auditoria import auditar
from app.services.coordenadas import completar_coordenadas

ENTIDADES = {
    "sondagens": "drill_holes",
    "sondagem": "drill_holes",
    "furos": "drill_holes",
    "drill_holes": "drill_holes",
    "amostras": "samples",
    "amostra": "samples",
    "samples": "samples",
    "resultados": "assays",
    "resultados_laboratoriais": "assays",
    "analises": "assays",
    "assays": "assays",
    "assay_results": "assays",
    "litologias": "lithologies",
    "litologia": "lithologies",
    "lithologies": "lithologies",
    # Fase 6
    "surveys": "surveys",  # F6-10
    "survey": "surveys",
    "desvios": "surveys",
    "amostras_superficie": "surface_samples",  # F6-11
    "surface_samples": "surface_samples",
    "alvos": "targets",  # F6-13
    "targets": "targets",
    "lavaria": "plant",
    "processamento": "plant",
    "plant": "plant",
    "resultados_diamantes": "diamonds",
    "diamantes": "diamonds",
    "diamonds": "diamonds",
    "minerais_indicadores": "indicators",
    "indicadores": "indicators",
    "indicators": "indicators",
}

ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "drill_holes": {
        "projecto": ("projecto", "projeto", "project", "project_code", "codigo_projecto",
                     "codigo do projecto", "projecto_codigo"),
        "codigo": ("codigo", "code", "furo", "hole", "hole_id", "id_furo", "codigo_furo"),
        "nome": ("nome", "name", "designacao"),
        "tipo": ("tipo", "type"),
        "estado": ("estado", "status"),
        "x": ("x", "este", "east"),
        "y": ("y", "norte", "north"),
        "z": ("z", "cota", "elevacao", "elevation"),
        "latitude": ("latitude", "lat"),
        "longitude": ("longitude", "lon", "long"),
        "azimute": ("azimute", "azimuth", "az"),
        "inclinacao": ("inclinacao", "inclination", "dip", "mergulho"),
        "profundidade_prevista": ("profundidade_prevista", "profundidade_planeada",
                                  "planned_depth", "depth_planned"),
        "profundidade_final": ("profundidade_final", "profundidade", "final_depth", "depth"),
        "data_inicio": ("data_inicio", "inicio", "start_date", "data de inicio"),
        "data_fim": ("data_fim", "fim", "end_date", "data de fim"),
        "sonda": ("sonda", "rig"),
        "notas": ("notas", "notes", "observacoes"),
        "sistema_coordenadas": ("sistema_coordenadas", "sistema", "crs", "datum", "epsg"),
        "metodo_levantamento": ("metodo_levantamento", "levantamento", "survey_method"),
        "alvo": ("alvo", "target", "anomalia", "codigo_alvo"),
    },
    "samples": {
        "projecto": ("projecto", "projeto", "project", "project_code", "codigo_projecto",
                     "projecto_codigo"),
        "furo": ("furo", "drill_hole", "hole", "hole_code", "codigo_furo", "furo_codigo"),
        "codigo": ("codigo", "code", "amostra", "sample", "sample_id", "id_amostra",
                   "codigo_amostra"),
        "tipo": ("tipo", "type"),
        "de": ("de", "from", "inicio", "start"),
        "ate": ("ate", "to", "fim", "end"),
        "peso_kg": ("peso_kg", "peso", "weight", "weight_kg"),
        "estado": ("estado", "status"),
        "data_recolha": ("data_recolha", "data", "collection_date", "data de recolha"),
        "recolhido_por": ("recolhido_por", "geologo", "collected_by"),
        "notas": ("notas", "notes", "observacoes"),
        "alvo": ("alvo", "target", "anomalia", "codigo_alvo"),
        # Fase 4
        "qaqc_tipo": ("qaqc", "qaqc_tipo", "tipo_qaqc", "qc_type"),
        "crm": ("crm", "padrao", "standard", "codigo_crm"),
        "original": ("original", "amostra_original", "duplicado_de", "parent"),
        "latitude": ("latitude", "lat"),
        "longitude": ("longitude", "lon", "long"),
        "x": ("x", "este", "east"),
        "y": ("y", "norte", "north"),
        "sistema_coordenadas": ("sistema_coordenadas", "sistema", "crs", "epsg"),
        "volume_m3": ("volume_m3", "volume"),
        "massa_humida_kg": ("massa_humida_kg", "massa_humida", "wet_mass_kg"),
        "massa_seca_kg": ("massa_seca_kg", "massa_seca", "dry_mass_kg"),
        "fracao_mm": ("fracao_mm", "fracao", "fraccao", "size_fraction"),
        "destino": ("destino", "destination"),
        "laboratorio": ("laboratorio", "laboratory", "lab"),
        "lote": ("lote", "guia", "guia_remessa", "batch", "despacho"),
        "data_envio": ("data_envio", "envio", "dispatch_date"),
        "data_recepcao": ("data_recepcao", "recepcao", "received_date"),
    },
    "assays": {
        "amostra": ("amostra", "sample", "sample_code", "codigo_amostra"),
        "laboratorio": ("laboratorio", "laboratory", "lab", "lab_code", "codigo_laboratorio"),
        "parametro": ("parametro", "parameter", "elemento", "element", "analise"),
        "valor": ("valor", "value", "resultado", "result", "teor"),
        "unidade": ("unidade", "unit"),
        "metodo": ("metodo", "method"),
        "limite_deteccao": ("limite_deteccao", "detection_limit", "ld"),
        "data_resultado": ("data_resultado", "data", "result_date"),
        "estado": ("estado", "status"),
    },
    "lithologies": {
        "codigo": ("codigo", "code", "litologia", "lithology"),
        "nome": ("nome", "name", "designacao"),
        "descricao": ("descricao", "description", "detalhe"),
        "cor": ("cor", "color", "colour"),
        "activo": ("activo", "ativo", "active"),
    },
    # F6-10
    "surveys": {
        "projecto": ("projecto", "projeto", "project", "project_code", "codigo_projecto"),
        "furo": ("furo", "holeid", "hole_id", "hole", "codigo_furo"),
        "profundidade": ("profundidade", "depth", "at", "prof"),
        "azimute": ("azimute", "azimuth", "az"),
        "inclinacao": ("inclinacao", "dip", "inclination", "mergulho"),
        "metodo": ("metodo", "method", "instrumento"),
    },
    # F6-13
    "targets": {
        "projecto": ("projecto", "projeto", "project", "project_code", "codigo_projecto"),
        "codigo": ("codigo", "code", "alvo", "target"),
        "nome": ("nome", "name"),
        "origem": ("origem", "source", "origin"),
        "sistema_coordenadas": ("sistema_coordenadas", "sistema", "crs", "epsg"),
        "centro_x": ("centro_x", "x", "este", "east"),
        "centro_y": ("centro_y", "y", "norte", "north"),
        "latitude": ("latitude", "lat"),
        "longitude": ("longitude", "lon", "long"),
        "area_ha": ("area_ha", "area"),
        "estado": ("estado", "status"),
        "prioridade": ("prioridade", "priority"),
        "descricao": ("descricao", "description", "notas"),
    },
    "plant": {
        "amostra": ("amostra", "sample", "sample_id", "codigo_amostra"),
        "data_entrada": ("data_entrada", "entrada", "date_in"),
        "data_tratamento": ("data_tratamento", "tratamento", "date_treated"),
        "massa_tratada_t": ("massa_tratada_t", "massa_tratada", "treated_t"),
        "corte_inferior_mm": ("corte_inferior_mm", "corte_inferior", "bottom_cut", "bottom_cut_mm"),
        "corte_superior_mm": ("corte_superior_mm", "corte_superior", "top_cut", "top_cut_mm"),
        "metodo_concentracao": ("metodo_concentracao", "metodo", "method"),
        "massa_concentrado_kg": ("massa_concentrado_kg", "massa_concentrado", "concentrate_kg"),
        "notas": ("notas", "notes", "observacoes"),
    },
    "diamonds": {
        "amostra": ("amostra", "sample", "sample_id", "codigo_amostra"),
        "numero_pedras": ("numero_pedras", "pedras", "stones"),
        "peso_total_ct": ("peso_total_ct", "quilates", "ct", "carats"),
        "maior_pedra_ct": ("maior_pedra_ct", "maior_pedra", "largest_stone_ct"),
        "data_resultado": ("data_resultado", "data", "date"),
        "gema_pct": ("gema_pct", "gema"),
        "quase_gema_pct": ("quase_gema_pct", "quase_gema", "near_gem"),
        "industrial_pct": ("industrial_pct", "industrial"),
        "cor": ("cor", "colour", "color"),
        "notas": ("notas", "notes", "observacoes"),
    },
    "indicators": {
        "amostra": ("amostra", "sample", "sample_id", "codigo_amostra"),
        "mineral": ("mineral",),
        "fracao_mm": ("fracao_mm", "fracao", "fraccao", "size_fraction"),
        "contagem_graos": ("contagem_graos", "graos", "contagem", "grains"),
        "massa_kg": ("massa_kg", "massa"),
        "grao": ("grao", "grain", "grain_id"),
        "cr2o3": ("cr2o3",),
        "cao": ("cao",),
        "mgo": ("mgo",),
        "tio2": ("tio2",),
        "notas": ("notas", "notes"),
    },
}
# F6-11: amostras de superfície usam os campos das amostras, sem furo nem profundidades
ALIASES["surface_samples"] = {c: a for c, a in ALIASES["samples"].items() if c not in ("furo", "de", "ate")}
# F6-13: distribuição por peneira DTC nas colunas +1_pedras, +1_ct, ..., +23_pedras, +23_ct
PENEIRAS = [f"+{i}" for i in range(1, 24)]

ROTULOS = {
    "drill_holes": "sondagens",
    "surveys": "surveys (desvios dos furos)",
    "samples": "amostras",
    "surface_samples": "amostras de superfície",
    "assays": "resultados laboratoriais",
    "lithologies": "litologias",
    "targets": "alvos",
    "plant": "processamento em lavaria",
    "diamonds": "resultados de diamantes (com peneiras)",
    "indicators": "minerais indicadores",
}
# colunas que não estão nos aliases mas fazem parte do modelo CSV (distribuição por peneira)
COLUNAS_EXTRA = {"diamonds": [f"{p}_{c}" for p in PENEIRAS for c in ("pedras", "ct")]}


def _canonica(entidade: str) -> str:
    chave = normalizar(entidade).replace("-", "_")
    canonica = ENTIDADES.get(chave)
    if canonica is None:
        raise HTTPException(404, f"Entidade de importação desconhecida: {entidade}")
    return canonica


def _ler_csv(conteudo: bytes) -> list[tuple[int, dict[str, Any]]]:
    texto = None
    for codificacao in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            texto = conteudo.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    if texto is None:
        raise HTTPException(422, "Não foi possível descodificar o ficheiro CSV")
    primeira = texto.splitlines()[0] if texto.splitlines() else ""
    delimitador = ","
    if primeira.count(";") > primeira.count(","):
        delimitador = ";"
    elif primeira.count("\t") > primeira.count(",") and primeira.count("\t") > primeira.count(";"):
        delimitador = "\t"
    leitor = csv.reader(io.StringIO(texto), delimiter=delimitador)
    linhas = list(leitor)
    if not linhas:
        return []
    cabecalhos = [normalizar(valor) for valor in linhas[0]]
    resultado: list[tuple[int, dict[str, Any]]] = []
    for numero, linha in enumerate(linhas[1:], start=2):
        if not any(str(valor).strip() for valor in linha):
            continue
        dados = {cabecalho: valor for cabecalho, valor in zip(cabecalhos, linha) if cabecalho}
        resultado.append((numero, dados))
    return resultado


def _ler_xlsx(conteudo: bytes) -> list[tuple[int, dict[str, Any]]]:
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - ficheiro inválido é erro do utilizador
        raise HTTPException(422, f"Ficheiro XLSX inválido: {exc}") from exc
    folha = livro.active
    if folha is None:
        raise HTTPException(422, "O ficheiro XLSX não tem folhas")
    iterador = folha.iter_rows(values_only=True)
    try:
        cabecalho = next(iterador)
    except StopIteration:
        return []
    cabecalhos = [normalizar(str(valor)) if valor is not None else "" for valor in cabecalho]
    resultado: list[tuple[int, dict[str, Any]]] = []
    for numero, linha in enumerate(iterador, start=2):
        if linha is None or not any(valor is not None and str(valor).strip() for valor in linha):
            continue
        dados = {cabecalho: valor for cabecalho, valor in zip(cabecalhos, linha) if cabecalho}
        resultado.append((numero, dados))
    livro.close()
    return resultado


def ler_ficheiro(nome: str, conteudo: bytes) -> list[tuple[int, dict[str, Any]]]:
    if not conteudo:
        raise HTTPException(422, "O ficheiro está vazio")
    extensao = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if extensao in ("csv", "txt"):
        return _ler_csv(conteudo)
    if extensao in ("xlsx", "xlsm"):
        return _ler_xlsx(conteudo)
    raise HTTPException(422, "Formato não suportado. Use CSV ou XLSX.")


def _campo(linha: dict[str, Any], entidade: str, campo: str) -> Any:
    for alias in ALIASES[entidade][campo]:
        chave = normalizar(alias)
        if chave in linha:
            valor = linha[chave]
            if isinstance(valor, str) and not valor.strip():
                continue
            return valor
    return None


def _texto(valor: Any) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    texto = str(valor).strip()
    return texto or None


def _obrigatorio(linha: dict[str, Any], entidade: str, campo: str) -> str:
    valor = _texto(_campo(linha, entidade, campo))
    if valor is None:
        raise ValueError(f"O campo '{campo}' é obrigatório")
    return valor


def _num(valor: Any, campo: str) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    texto = str(valor).strip().replace(" ", "")
    if not texto:
        return None
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError as exc:
        raise ValueError(f"O campo '{campo}' tem um valor numérico inválido: {valor}") from exc


def _data(valor: Any, campo: str) -> date | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    if not texto:
        return None
    texto = texto.split("T")[0].split(" ")[0]
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError(f"O campo '{campo}' tem uma data inválida: {valor}")


def _booleano(valor: Any) -> bool | None:
    if valor is None:
        return None
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    texto = normalizar(str(valor))
    if not texto:
        return None
    return texto in ("sim", "s", "yes", "y", "true", "1", "verdadeiro", "activo", "ativo")


def _estado(valor: Any) -> str | None:
    if valor is None:
        return None
    texto = normalizar(str(valor)).replace(" ", "_").replace("-", "_")
    return texto or None


def _projecto(db: Session, company_id: str, codigo: str) -> Project | None:
    termo = codigo.strip().lower()
    return db.scalar(select(Project).where(
        Project.company_id == company_id,
        Project.eliminado_em.is_(None),
        or_(func.lower(Project.codigo) == termo, func.lower(Project.nome) == termo),
    ))


def _laboratorio(db: Session, company_id: str, codigo: str) -> Laboratory | None:
    termo = codigo.strip().lower()
    return db.scalar(select(Laboratory).where(
        Laboratory.company_id == company_id,
        or_(func.lower(Laboratory.codigo) == termo, func.lower(Laboratory.nome) == termo),
    ))


def _furo(db: Session, project_id: str, codigo: str) -> DrillHole | None:
    return db.scalar(select(DrillHole).where(
        DrillHole.project_id == project_id, func.lower(DrillHole.codigo) == codigo.strip().lower(),
    ))


def _amostra(db: Session, company_id: str, codigo: str) -> Sample | None:
    return db.scalar(select(Sample).where(
        Sample.company_id == company_id, func.lower(Sample.codigo) == codigo.strip().lower(),
    ))


def _preparar_sondagem(db: Session, company_id: str, linha: dict[str, Any]):
    projecto_codigo = _obrigatorio(linha, "drill_holes", "projecto")
    projeto = _projecto(db, company_id, projecto_codigo)
    if projeto is None:
        raise ValueError(f"Projecto '{projecto_codigo}' não encontrado")
    dados: dict[str, Any] = {
        "project_id": projeto.id,
        "codigo": _obrigatorio(linha, "drill_holes", "codigo"),
    }
    opcionais = {
        "nome": _texto(_campo(linha, "drill_holes", "nome")),
        "tipo": _estado(_campo(linha, "drill_holes", "tipo")),
        "estado": _estado(_campo(linha, "drill_holes", "estado")),
        "x": _num(_campo(linha, "drill_holes", "x"), "x"),
        "y": _num(_campo(linha, "drill_holes", "y"), "y"),
        "z": _num(_campo(linha, "drill_holes", "z"), "z"),
        "latitude": _num(_campo(linha, "drill_holes", "latitude"), "latitude"),
        "longitude": _num(_campo(linha, "drill_holes", "longitude"), "longitude"),
        "azimute": _num(_campo(linha, "drill_holes", "azimute"), "azimute"),
        "inclinacao": _num(_campo(linha, "drill_holes", "inclinacao"), "inclinacao"),
        "profundidade_prevista": _num(
            _campo(linha, "drill_holes", "profundidade_prevista"), "profundidade_prevista"),
        "profundidade_final": _num(
            _campo(linha, "drill_holes", "profundidade_final"), "profundidade_final"),
        "data_inicio": _data(_campo(linha, "drill_holes", "data_inicio"), "data_inicio"),
        "data_fim": _data(_campo(linha, "drill_holes", "data_fim"), "data_fim"),
        "sonda": _texto(_campo(linha, "drill_holes", "sonda")),
        "notas": _texto(_campo(linha, "drill_holes", "notas")),
        "sistema_coordenadas": _texto(_campo(linha, "drill_holes", "sistema_coordenadas")),
        "metodo_levantamento": _texto(_campo(linha, "drill_holes", "metodo_levantamento")),
    }
    dados.update({chave: valor for chave, valor in opcionais.items() if valor is not None})
    alvo_codigo = _texto(_campo(linha, "drill_holes", "alvo"))
    if alvo_codigo:
        dados["target_id"] = _alvo_id(db, company_id, projeto.id, alvo_codigo)
    modelo = FuroCriar(**dados)
    # F3-02: sistema de coordenadas e método de levantamento, com as mesmas regras do formulário
    loc = modelo.model_dump()
    loc["metodo_levantamento"] = localizacao.metodo_levantamento(loc.get("metodo_levantamento"))
    localizacao.resolver(db, company_id, loc)
    modelo = modelo.model_copy(update={c: loc[c] for c in
                                       ("x", "y", "latitude", "longitude", "sistema_coordenadas", "metodo_levantamento")})
    previa = {
        "projecto": projeto.codigo, "codigo": modelo.codigo, "tipo": modelo.tipo,
        "estado": modelo.estado, "profundidade_final": modelo.profundidade_final,
    }
    return modelo, previa, (projeto.id, modelo.codigo.lower())


def _alvo_id(db: Session, company_id: str, project_id: str, codigo: str) -> str:
    alvo = db.scalar(select(Target).where(Target.company_id == company_id, Target.project_id == project_id,
                                          Target.eliminado_em.is_(None),
                                          func.lower(Target.codigo) == codigo.strip().lower()))
    if alvo is None:
        raise ValueError(f"Alvo '{codigo}' não encontrado no projecto")
    return alvo.id


def _preparar_amostra(db: Session, company_id: str, linha: dict[str, Any]):
    projecto_codigo = _obrigatorio(linha, "samples", "projecto")
    projeto = _projecto(db, company_id, projecto_codigo)
    if projeto is None:
        raise ValueError(f"Projecto '{projecto_codigo}' não encontrado")
    dados: dict[str, Any] = {
        "project_id": projeto.id,
        "codigo": _obrigatorio(linha, "samples", "codigo"),
    }
    furo_codigo = _texto(_campo(linha, "samples", "furo"))
    if furo_codigo:
        furo = _furo(db, projeto.id, furo_codigo)
        if furo is None:
            raise ValueError(f"Furo '{furo_codigo}' não encontrado no projecto")
        dados["drill_hole_id"] = furo.id
    opcionais = {
        "tipo": _estado(_campo(linha, "samples", "tipo")),
        "de": _num(_campo(linha, "samples", "de"), "de"),
        "ate": _num(_campo(linha, "samples", "ate"), "ate"),
        "peso_kg": _num(_campo(linha, "samples", "peso_kg"), "peso_kg"),
        "estado": _estado(_campo(linha, "samples", "estado")),
        "data_recolha": _data(_campo(linha, "samples", "data_recolha"), "data_recolha"),
        "recolhido_por": _texto(_campo(linha, "samples", "recolhido_por")),
        "notas": _texto(_campo(linha, "samples", "notas")),
    }
    dados.update({chave: valor for chave, valor in opcionais.items() if valor is not None})
    if dados.get("drill_hole_id") and dados.get("ate") is not None:
        furo = db.get(DrillHole, dados["drill_hole_id"])
        if furo and furo.profundidade_final is not None and dados["ate"] > furo.profundidade_final:
            raise ValueError(
                f"A amostra excede a profundidade final do furo ({furo.profundidade_final} m)")
    # F3-04: amostra de furo herda o alvo do furo; amostra de superfície indica o alvo
    if dados.get("drill_hole_id"):
        furo = db.get(DrillHole, dados["drill_hole_id"])
        if furo is not None and furo.target_id:
            dados["target_id"] = furo.target_id
    alvo_codigo = _texto(_campo(linha, "samples", "alvo"))
    if alvo_codigo and not dados.get("target_id"):
        dados["target_id"] = _alvo_id(db, company_id, projeto.id, alvo_codigo)
    # Fase 4: QA/QC, coordenadas de superfície, massas, envio
    extra = {
        "qaqc_tipo": _estado(_campo(linha, "samples", "qaqc_tipo")),
        "latitude": _num(_campo(linha, "samples", "latitude"), "latitude"),
        "longitude": _num(_campo(linha, "samples", "longitude"), "longitude"),
        "x": _num(_campo(linha, "samples", "x"), "x"),
        "y": _num(_campo(linha, "samples", "y"), "y"),
        "sistema_coordenadas": _texto(_campo(linha, "samples", "sistema_coordenadas")),
        "volume_m3": _num(_campo(linha, "samples", "volume_m3"), "volume_m3"),
        "massa_humida_kg": _num(_campo(linha, "samples", "massa_humida_kg"), "massa_humida_kg"),
        "massa_seca_kg": _num(_campo(linha, "samples", "massa_seca_kg"), "massa_seca_kg"),
        "fracao_mm": _texto(_campo(linha, "samples", "fracao_mm")),
        "destino": _estado(_campo(linha, "samples", "destino")),
        "lote": _texto(_campo(linha, "samples", "lote")),
        "data_envio": _data(_campo(linha, "samples", "data_envio"), "data_envio"),
        "data_recepcao": _data(_campo(linha, "samples", "data_recepcao"), "data_recepcao"),
    }
    dados.update({c: v for c, v in extra.items() if v is not None})
    crm_codigo = _texto(_campo(linha, "samples", "crm"))
    if crm_codigo:
        crm = db.scalar(select(CatalogItem).where(CatalogItem.company_id == company_id, CatalogItem.tipo == "crm",
                                                  func.lower(CatalogItem.codigo) == crm_codigo.lower()))
        if crm is None:
            raise ValueError(f"Padrão CRM '{crm_codigo}' não está no catálogo")
        dados["crm_id"] = crm.id
    original_codigo = _texto(_campo(linha, "samples", "original"))
    if original_codigo:
        original = _amostra(db, company_id, original_codigo)
        if original is None:
            raise ValueError(f"Amostra original '{original_codigo}' não encontrada")
        dados["amostra_original_id"] = original.id
    laboratorio_codigo = _texto(_campo(linha, "samples", "laboratorio"))
    if laboratorio_codigo:
        laboratorio = _laboratorio(db, company_id, laboratorio_codigo)
        if laboratorio is None:
            raise ValueError(f"Laboratório '{laboratorio_codigo}' não encontrado")
        dados["laboratory_id"] = laboratorio.id
    modelo = AmostraCriar(**dados)
    valores = modelo.model_dump(mode="json") | modelo.model_dump(exclude={"custodia"})
    furo_obj = db.get(DrillHole, modelo.drill_hole_id) if modelo.drill_hole_id else None
    validar_amostra(db, company_id, valores, projeto, furo_obj)
    modelo = modelo.model_copy(update={c: valores.get(c) for c in (
        "latitude", "longitude", "x", "y", "sistema_coordenadas", "crm_id", "amostra_original_id")})
    previa = {
        "projecto": projeto.codigo, "furo": furo_codigo, "codigo": modelo.codigo,
        "de": modelo.de, "ate": modelo.ate, "estado": modelo.estado,
    }
    return modelo, previa, (company_id, modelo.codigo.lower())


def _preparar_resultado(db: Session, company_id: str, linha: dict[str, Any]):
    amostra_codigo = _obrigatorio(linha, "assays", "amostra")
    amostra = _amostra(db, company_id, amostra_codigo)
    if amostra is None:
        raise ValueError(f"Amostra '{amostra_codigo}' não encontrada")
    laboratorio_codigo = _obrigatorio(linha, "assays", "laboratorio")
    laboratorio = _laboratorio(db, company_id, laboratorio_codigo)
    if laboratorio is None:
        raise ValueError(f"Laboratório '{laboratorio_codigo}' não encontrado")
    bruto = _campo(linha, "assays", "valor")
    abaixo_ld = False
    # F4-10: «<0,005» ou «<LD» = abaixo do limite de detecção
    if isinstance(bruto, str) and bruto.strip().startswith("<"):
        abaixo_ld = True
        resto = bruto.strip()[1:].strip()
        valor = None if resto.upper() in ("", "LD", "DL", "LOD") else _num(resto, "valor")
    else:
        valor = _num(bruto, "valor")
        if valor is None:
            raise ValueError("O campo 'valor' é obrigatório")
    dados: dict[str, Any] = {
        "sample_id": amostra.id,
        "laboratory_id": laboratorio.id,
        "parametro": _obrigatorio(linha, "assays", "parametro"),
        "valor": valor,
        "abaixo_ld": abaixo_ld,
    }
    opcionais = {
        "unidade": _texto(_campo(linha, "assays", "unidade")),
        "metodo": _texto(_campo(linha, "assays", "metodo")),
        "limite_deteccao": _num(_campo(linha, "assays", "limite_deteccao"), "limite_deteccao"),
        "data_resultado": _data(_campo(linha, "assays", "data_resultado"), "data_resultado"),
        "estado": _estado(_campo(linha, "assays", "estado")),
    }
    dados.update({chave: valor for chave, valor in opcionais.items() if valor is not None})
    modelo = ResultadoCriar(**dados)
    # F2-16: parâmetro/método/unidade/LD conferidos com o catálogo de parâmetros analíticos
    modelo = modelo.model_copy(update=resolver_parametro(
        db, company_id, modelo.parametro, modelo.metodo, modelo.unidade, modelo.limite_deteccao))
    ld = {"valor": modelo.valor, "abaixo_ld": modelo.abaixo_ld, "limite_deteccao": modelo.limite_deteccao}
    if ld["abaixo_ld"] and not ld["limite_deteccao"]:
        raise ValueError("«<LD» sem limite de detecção: indique a coluna limite_deteccao ou defina-o no catálogo")
    if ld["abaixo_ld"]:
        ld["valor"] = ld["limite_deteccao"]
    elif ld["limite_deteccao"] and ld["valor"] is not None and ld["valor"] < ld["limite_deteccao"]:
        ld["abaixo_ld"] = True
    modelo = modelo.model_copy(update=ld)
    previa = {
        "amostra": amostra.codigo, "laboratorio": laboratorio.codigo,
        "parametro": modelo.parametro, "valor": modelo.valor, "unidade": modelo.unidade,
        "estado": modelo.estado,
    }
    chave = (amostra.id, laboratorio.id, modelo.parametro.lower(),
             (modelo.metodo or "").lower())
    return modelo, previa, chave


def _preparar_litologia(db: Session, company_id: str, linha: dict[str, Any]):
    dados: dict[str, Any] = {
        "codigo": _obrigatorio(linha, "lithologies", "codigo"),
        "nome": _obrigatorio(linha, "lithologies", "nome"),
    }
    opcionais = {
        "descricao": _texto(_campo(linha, "lithologies", "descricao")),
        "cor": _texto(_campo(linha, "lithologies", "cor")),
        "activo": _booleano(_campo(linha, "lithologies", "activo")),
    }
    dados.update({chave: valor for chave, valor in opcionais.items() if valor is not None})
    modelo = LitologiaCriar(**dados)
    previa = {"codigo": modelo.codigo, "nome": modelo.nome, "cor": modelo.cor}
    return modelo, previa, (company_id, modelo.codigo.lower())


# ---------------------------------------------------------------- Fase 6 (F6-10, F6-11, F6-13)
def _furo_por_codigo(db: Session, company_id: str, linha: dict[str, Any], entidade: str) -> DrillHole:
    furo_codigo = _obrigatorio(linha, entidade, "furo")
    projecto_codigo = _texto(_campo(linha, entidade, "projecto"))
    consulta = select(DrillHole).where(DrillHole.company_id == company_id, DrillHole.eliminado_em.is_(None),
                                       func.lower(DrillHole.codigo) == furo_codigo.lower())
    if projecto_codigo:
        projeto = _projecto(db, company_id, projecto_codigo)
        if projeto is None:
            raise ValueError(f"Projecto '{projecto_codigo}' não encontrado")
        consulta = consulta.where(DrillHole.project_id == projeto.id)
    furos = list(db.scalars(consulta.limit(2)))
    if not furos:
        raise ValueError(f"Furo '{furo_codigo}' não encontrado")
    if len(furos) > 1:
        raise ValueError(f"Há vários furos '{furo_codigo}': indique a coluna projecto")
    return furos[0]


def _preparar_survey(db: Session, company_id: str, linha: dict[str, Any]):
    from app.schemas import SurveyCriar
    furo = _furo_por_codigo(db, company_id, linha, "surveys")
    modelo = SurveyCriar(
        profundidade=_num(_campo(linha, "surveys", "profundidade"), "profundidade"),
        azimute=_num(_campo(linha, "surveys", "azimute"), "azimute"),
        inclinacao=_num(_campo(linha, "surveys", "inclinacao"), "inclinacao"),
        metodo=_texto(_campo(linha, "surveys", "metodo")))
    if furo.profundidade_final is not None and modelo.profundidade > furo.profundidade_final:
        raise ValueError(f"A profundidade do survey excede a profundidade final do furo ({furo.profundidade_final} m)")
    previa = {"furo": furo.codigo, "profundidade": modelo.profundidade, "azimute": modelo.azimute,
              "inclinacao": modelo.inclinacao}
    return {"furo": furo, "modelo": modelo}, previa, (furo.id, modelo.profundidade)


def _preparar_amostra_superficie(db: Session, company_id: str, linha: dict[str, Any]):
    """F6-11: amostras de superfície (solo, sedimento, aluvião, indicadores, volumétricas de poço/trincheira)."""
    modelo, previa, chave = _preparar_amostra(db, company_id, linha)
    if modelo.drill_hole_id:
        raise ValueError("Amostra de superfície não tem furo: use a importação de amostras")
    if modelo.latitude is None and modelo.x is None:
        raise ValueError("Amostra de superfície sem coordenadas (latitude/longitude ou X/Y com sistema)")
    previa = {k: v for k, v in previa.items() if k not in ("furo", "de", "ate")}
    previa.update({"tipo": modelo.tipo, "latitude": modelo.latitude, "longitude": modelo.longitude})
    return modelo, previa, chave


def _opcao(valor: Any, opcoes: dict[str, str], campo: str) -> str | None:
    """Aceita a chave («geofisica_magnetica») ou o rótulo («Geofísica — magnética»)."""
    texto = _texto(valor)
    if texto is None:
        return None

    def _chave(t: str) -> str:
        return "".join(c for c in normalizar(t) if c.isalnum())

    alvo = _chave(texto)
    for chave, rotulo in opcoes.items():
        if alvo in (_chave(chave), _chave(rotulo)):
            return chave
    raise ValueError(f"{campo} '{texto}' inválido: use {', '.join(opcoes)}")


def _preparar_alvo(db: Session, company_id: str, linha: dict[str, Any]):
    from app.routers import targets as rt
    projecto_codigo = _obrigatorio(linha, "targets", "projecto")
    projeto = _projecto(db, company_id, projecto_codigo)
    if projeto is None:
        raise ValueError(f"Projecto '{projecto_codigo}' não encontrado")
    dados = {
        "project_id": projeto.id, "codigo": _obrigatorio(linha, "targets", "codigo"),
        "nome": _texto(_campo(linha, "targets", "nome")),
        "origem": _opcao(_campo(linha, "targets", "origem"), rt.ORIGENS, "origem"),
        "sistema_coordenadas": _texto(_campo(linha, "targets", "sistema_coordenadas")),
        "centro_x": _num(_campo(linha, "targets", "centro_x"), "centro_x"),
        "centro_y": _num(_campo(linha, "targets", "centro_y"), "centro_y"),
        "latitude": _num(_campo(linha, "targets", "latitude"), "latitude"),
        "longitude": _num(_campo(linha, "targets", "longitude"), "longitude"),
        "area_ha": _num(_campo(linha, "targets", "area_ha"), "area_ha"),
        "estado": _opcao(_campo(linha, "targets", "estado"), rt.ESTADOS, "estado"),
        "prioridade": _opcao(_campo(linha, "targets", "prioridade"), rt.PRIORIDADES, "prioridade"),
        "descricao": _texto(_campo(linha, "targets", "descricao")),
    }
    if dados["origem"] is None:
        raise ValueError("O campo 'origem' é obrigatório")
    modelo = rt.AlvoCriar(**{k: v for k, v in dados.items() if v is not None})
    valores = modelo.model_dump()
    rt._localizar(db, company_id, valores)
    previa = {"projecto": projeto.codigo, "codigo": modelo.codigo, "origem": modelo.origem, "estado": modelo.estado}
    return valores, previa, (company_id, modelo.codigo.lower())


def _amostra_obrigatoria(db: Session, company_id: str, linha: dict[str, Any], entidade: str) -> Sample:
    codigo = _obrigatorio(linha, entidade, "amostra")
    amostra = _amostra(db, company_id, codigo)
    if amostra is None or amostra.eliminado_em is not None:
        raise ValueError(f"Amostra '{codigo}' não encontrada")
    return amostra


def _preparar_lavaria(db: Session, company_id: str, linha: dict[str, Any]):
    from app.routers.lavaria import METODOS_CONCENTRACAO, ProcessamentoCriar
    from app.services.amostras import TIPOS_BULK
    amostra = _amostra_obrigatoria(db, company_id, linha, "plant")
    if amostra.tipo not in TIPOS_BULK:
        raise ValueError(f"A amostra '{amostra.codigo}' não é volumétrica nem mini-bulk")
    metodo = _texto(_campo(linha, "plant", "metodo_concentracao"))
    if metodo:
        metodo = _opcao(metodo, METODOS_CONCENTRACAO, "metodo_concentracao")
    dados = {
        "data_entrada": _data(_campo(linha, "plant", "data_entrada"), "data_entrada"),
        "data_tratamento": _data(_campo(linha, "plant", "data_tratamento"), "data_tratamento"),
        "massa_tratada_t": _num(_campo(linha, "plant", "massa_tratada_t"), "massa_tratada_t"),
        "corte_inferior_mm": _num(_campo(linha, "plant", "corte_inferior_mm"), "corte_inferior_mm"),
        "corte_superior_mm": _num(_campo(linha, "plant", "corte_superior_mm"), "corte_superior_mm"),
        "metodo_concentracao": metodo,
        "massa_concentrado_kg": _num(_campo(linha, "plant", "massa_concentrado_kg"), "massa_concentrado_kg"),
        "notas": _texto(_campo(linha, "plant", "notas")),
    }
    if dados["data_entrada"] is None:
        raise ValueError("O campo 'data_entrada' é obrigatório")
    modelo = ProcessamentoCriar(**{k: v for k, v in dados.items() if v is not None})
    previa = {"amostra": amostra.codigo, "data_entrada": modelo.data_entrada.isoformat(),
              "massa_tratada_t": modelo.massa_tratada_t, "corte_inferior_mm": modelo.corte_inferior_mm}
    return {"sample_id": amostra.id, **modelo.model_dump()}, previa, (amostra.id, modelo.data_entrada)


def _preparar_diamante(db: Session, company_id: str, linha: dict[str, Any]):
    from app.routers.diamantes import DiamanteCriar, _validar_diamante
    amostra = _amostra_obrigatoria(db, company_id, linha, "diamonds")
    distribuicao = {}
    for peneira in PENEIRAS:
        pedras = _num(linha.get(normalizar(f"{peneira}_pedras")), f"{peneira}_pedras")
        ct = _num(linha.get(normalizar(f"{peneira}_ct")), f"{peneira}_ct")
        if pedras or ct:
            distribuicao[peneira] = {"pedras": int(pedras or 0), "ct": ct or 0.0}
    qualidade: dict[str, Any] = {c: _num(_campo(linha, "diamonds", c), c)
                                 for c in ("gema_pct", "quase_gema_pct", "industrial_pct")}
    qualidade["cor"] = _texto(_campo(linha, "diamonds", "cor"))
    qualidade = {k: v for k, v in qualidade.items() if v is not None}
    pedras = _num(_campo(linha, "diamonds", "numero_pedras"), "numero_pedras")
    ct = _num(_campo(linha, "diamonds", "peso_total_ct"), "peso_total_ct")
    if pedras is None and distribuicao:
        pedras = sum(c["pedras"] for c in distribuicao.values())
    if ct is None and distribuicao:
        ct = round(sum(c["ct"] for c in distribuicao.values()), 4)
    if pedras is None or ct is None:
        raise ValueError("Indique numero_pedras e peso_total_ct (ou a distribuição por peneira)")
    modelo = DiamanteCriar(sample_id=amostra.id, numero_pedras=int(pedras), peso_total_ct=ct,
                           maior_pedra_ct=_num(_campo(linha, "diamonds", "maior_pedra_ct"), "maior_pedra_ct"),
                           distribuicao=distribuicao or None, qualidade=qualidade or None,
                           data_resultado=_data(_campo(linha, "diamonds", "data_resultado"), "data_resultado"),
                           notas=_texto(_campo(linha, "diamonds", "notas")))
    valores = _validar_diamante(db, amostra, modelo.model_dump(mode="json") | {"data_resultado": modelo.data_resultado})
    previa = {"amostra": amostra.codigo, "numero_pedras": modelo.numero_pedras, "peso_total_ct": modelo.peso_total_ct,
              "peneiras": len(distribuicao)}
    return valores, previa, (amostra.id, modelo.data_resultado)


def _preparar_indicador(db: Session, company_id: str, linha: dict[str, Any]):
    """Uma linha por grão analisado (ou só a contagem). As linhas da mesma amostra, mineral e fracção juntam-se
    num registo; a contagem de grãos vem da linha que a indicar."""
    from app.services.diamantes import MINERAIS_INDICADORES, OXIDOS
    amostra = _amostra_obrigatoria(db, company_id, linha, "indicators")
    mineral = _opcao(_campo(linha, "indicators", "mineral"), MINERAIS_INDICADORES, "mineral")
    if mineral is None:
        raise ValueError("O campo 'mineral' é obrigatório")
    fracao = _texto(_campo(linha, "indicators", "fracao_mm")) or amostra.fracao_mm
    contagem = _num(_campo(linha, "indicators", "contagem_graos"), "contagem_graos")
    analise: dict[str, Any] = {o: _num(_campo(linha, "indicators", o), o) for o in OXIDOS}
    analise = {k: v for k, v in analise.items() if v is not None}
    grao = _texto(_campo(linha, "indicators", "grao"))
    if analise:
        analise["grao"] = grao or ""
    if contagem is None and not analise:
        raise ValueError("Indique contagem_graos ou a química de um grão (cr2o3, cao, mgo, tio2)")
    valores = {"sample_id": amostra.id, "mineral": mineral, "fracao_mm": fracao,
               "contagem_graos": int(contagem) if contagem is not None else None,
               "massa_kg": _num(_campo(linha, "indicators", "massa_kg"), "massa_kg"),
               "analises": [analise] if analise else [], "notas": _texto(_campo(linha, "indicators", "notas"))}
    previa = {"amostra": amostra.codigo, "mineral": mineral, "fracao_mm": fracao,
              "contagem_graos": valores["contagem_graos"], "grao": grao}
    # a chave inclui o grão: só se repete se o mesmo grão aparecer duas vezes
    return valores, previa, (amostra.id, mineral, (fracao or "").lower(), (grao or "").lower() or id(valores))


def _juntar_indicadores(db: Session, itens: list[dict], erros: list[ErroImportacao]) -> list[dict]:
    """Junta as linhas por (amostra, mineral, fracção) e valida cada registo como no formulário."""
    from app.routers.diamantes import _validar_indicador
    grupos: dict[tuple, dict] = {}
    for item in itens:
        v = item["modelo"]
        chave = (v["sample_id"], v["mineral"], (v["fracao_mm"] or "").lower())
        g = grupos.setdefault(chave, {"linha": item["linha"], "previa": item["previa"],
                                      "modelo": {**v, "analises": [], "contagem_graos": None}})
        g["modelo"]["analises"] += v["analises"]
        for campo in ("contagem_graos", "massa_kg", "notas"):
            if v[campo] is not None:
                g["modelo"][campo] = v[campo]
    saida = []
    for chave, g in grupos.items():
        m = g["modelo"]
        try:
            if m["contagem_graos"] is None:
                raise ValueError("Falta contagem_graos neste mineral/fracção")
            for i, a in enumerate(m["analises"], start=1):
                a["grao"] = a.get("grao") or str(i)
            m["analises"] = m["analises"] or None
            if db.scalar(select(IndicatorMineral).where(
                    IndicatorMineral.sample_id == chave[0], IndicatorMineral.mineral == chave[1],
                    func.lower(func.coalesce(IndicatorMineral.fracao_mm, "")) == chave[2]).limit(1)):
                raise ValueError("Já existe este mineral/fracção nesta amostra")
            g["modelo"] = _validar_indicador(db.get(Sample, chave[0]), m)
            g["previa"] = {**g["previa"], "contagem_graos": m["contagem_graos"],
                           "graos_analisados": len(m["analises"] or [])}
            g["previa"].pop("grao", None)
            saida.append(g)
        except (ValueError, TypeError) as exc:
            erros.append(ErroImportacao(linha=g["linha"], mensagem=str(exc)))
        except HTTPException as exc:
            erros.append(ErroImportacao(linha=g["linha"], mensagem=str(exc.detail)))
    return saida


PREPARADORES = {
    "drill_holes": _preparar_sondagem,
    "samples": _preparar_amostra,
    "assays": _preparar_resultado,
    "lithologies": _preparar_litologia,
    "surveys": _preparar_survey,
    "surface_samples": _preparar_amostra_superficie,
    "targets": _preparar_alvo,
    "plant": _preparar_lavaria,
    "diamonds": _preparar_diamante,
    "indicators": _preparar_indicador,
}


def _existe_no_bd(db: Session, entidade: str, company_id: str, chave: tuple) -> bool:
    if entidade == "surveys":
        hole_id, profundidade = chave
        return db.scalar(select(DrillSurvey).where(DrillSurvey.drill_hole_id == hole_id,
                                                   DrillSurvey.profundidade == profundidade).limit(1)) is not None
    if entidade == "targets":
        _, codigo = chave
        return db.scalar(select(Target).where(Target.company_id == company_id,
                                              func.lower(Target.codigo) == codigo).limit(1)) is not None
    if entidade == "plant":
        sample_id, data_entrada = chave
        return db.scalar(select(PlantProcessing).where(
            PlantProcessing.sample_id == sample_id, PlantProcessing.data_entrada == data_entrada).limit(1)) is not None
    if entidade == "diamonds":
        sample_id, data_resultado = chave
        condicao = DiamondResult.data_resultado.is_(None) if data_resultado is None \
            else DiamondResult.data_resultado == data_resultado
        return db.scalar(select(DiamondResult).where(DiamondResult.sample_id == sample_id,
                                                     condicao).limit(1)) is not None
    if entidade == "indicators":
        return False  # verificado depois de juntar as linhas (_juntar_indicadores)
    if entidade == "drill_holes":
        project_id, codigo = chave
        return db.scalar(select(DrillHole).where(
            DrillHole.project_id == project_id,
            func.lower(DrillHole.codigo) == codigo).limit(1)) is not None
    if entidade in ("samples", "surface_samples"):
        _, codigo = chave
        return db.scalar(select(Sample).where(
            Sample.company_id == company_id,
            func.lower(Sample.codigo) == codigo).limit(1)) is not None
    if entidade == "lithologies":
        _, codigo = chave
        return db.scalar(select(Lithology).where(
            Lithology.company_id == company_id,
            func.lower(Lithology.codigo) == codigo).limit(1)) is not None
    sample_id, laboratory_id, parametro, metodo = chave
    condicoes = [
        AssayResult.sample_id == sample_id,
        AssayResult.laboratory_id == laboratory_id,
        func.lower(AssayResult.parametro) == parametro,
        func.lower(func.coalesce(AssayResult.metodo, "")) == metodo,
    ]
    return db.scalar(select(AssayResult).where(*condicoes).limit(1)) is not None


def _construir(entidade: str, company_id: str, modelo, ctx: Contexto):
    if entidade == "surveys":
        return DrillSurvey(company_id=company_id, drill_hole_id=modelo["furo"].id, **modelo["modelo"].model_dump())
    if entidade == "targets":
        return Target(company_id=company_id, **modelo)
    if entidade == "plant":
        return PlantProcessing(company_id=company_id, **modelo)
    if entidade == "diamonds":
        return DiamondResult(company_id=company_id, **modelo)
    if entidade == "indicators":
        return IndicatorMineral(company_id=company_id, **modelo)
    valores = modelo.model_dump()
    if entidade == "drill_holes":
        return DrillHole(company_id=company_id, **completar_coordenadas(valores))
    if entidade in ("samples", "surface_samples"):
        return Sample(company_id=company_id, **valores)
    if entidade == "lithologies":
        return Lithology(company_id=company_id, **valores)
    estado = valores.pop("estado", "preliminar")
    resultado = AssayResult(company_id=company_id, estado=estado, **valores)
    if estado == "validado":
        resultado.validado_por = ctx.utilizador.id
        resultado.validado_em = agora()
    return resultado


def _mensagem(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        partes = []
        for erro in exc.errors():
            campo = ".".join(str(parte) for parte in erro.get("loc", ()) if parte != "body")
            partes.append(f"{campo}: {erro.get('msg', 'valor inválido').removeprefix('Value error, ')}")
        return "; ".join(partes)
    return str(exc)


def processar(db: Session, ctx: Contexto, entidade: str, nome_ficheiro: str, conteudo: bytes,
              confirmar: bool) -> ImportacaoSaida:
    company_id = ctx.company_id
    if not company_id:
        raise HTTPException(400, "Indique a empresa no cabeçalho X-Company-ID")
    canonica = _canonica(entidade)
    linhas = ler_ficheiro(nome_ficheiro, conteudo)
    if not linhas:
        raise HTTPException(422, "O ficheiro não contém linhas de dados")

    erros: list[ErroImportacao] = []
    itens: list[dict[str, Any]] = []
    chaves: set[tuple] = set()
    for numero, linha in linhas:
        try:
            modelo, previa, chave = PREPARADORES[canonica](db, company_id, linha)
            if canonica == "assays" and modelo.estado == "validado" and not ctx.superadmin \
                    and ("assays", "validate") not in ctx.permissoes:
                raise ValueError("Sem permissão para importar resultados já validados")
            if chave in chaves:
                raise ValueError("Registo duplicado dentro do ficheiro")
            if _existe_no_bd(db, canonica, company_id, chave):
                raise ValueError("Já existe um registo com esta chave na empresa")
            chaves.add(chave)
            itens.append({"linha": numero, "modelo": modelo, "previa": {"linha": numero, **previa}})
        except (ValueError, ValidationError) as exc:
            erros.append(ErroImportacao(linha=numero, mensagem=_mensagem(exc)))
        except HTTPException as exc:
            erros.append(ErroImportacao(linha=numero, mensagem=str(exc.detail)))

    if canonica == "indicators":
        itens = _juntar_indicadores(db, itens, erros)
        erros.sort(key=lambda e: e.linha)
    previa = [item["previa"] for item in itens[:10]]
    if erros:
        registo = _registar(db, ctx, canonica, nome_ficheiro, "com_erros", len(linhas), 0, erros) \
            if confirmar else None
        return ImportacaoSaida(validos=len(itens), criados=0, ignorados=len(erros),
                               previa=previa, erros=erros, registo_id=registo)
    if not confirmar:
        return ImportacaoSaida(validos=len(itens), criados=0, ignorados=0,
                               previa=previa, erros=[])

    try:
        for item in itens:
            db.add(_construir(canonica, company_id, item["modelo"], ctx))
        db.flush()
        auditar(db, ctx, "importar", canonica, None,
                depois={"ficheiro": nome_ficheiro, "registos": len(itens)})
        registo = _registar(db, ctx, canonica, nome_ficheiro, "importado", len(linhas), len(itens), [],
                            commit=False)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        falha = [ErroImportacao(linha=0, mensagem=f"Falha ao gravar os dados ({exc.__class__.__name__})")]
        registo = _registar(db, ctx, canonica, nome_ficheiro, "falhou", len(linhas), 0, falha)
        return ImportacaoSaida(validos=len(itens), criados=0, ignorados=len(erros), previa=previa,
                               erros=falha, registo_id=registo)
    return ImportacaoSaida(validos=len(itens), criados=len(itens), ignorados=0,
                           previa=previa, erros=[], registo_id=registo)


def _registar(db: Session, ctx: Contexto, entidade: str, ficheiro: str, estado: str, linhas: int, criados: int,
              erros: list[ErroImportacao], commit: bool = True) -> str:
    """F6-12: registo da importação, com os erros por linha para descarregar mais tarde."""
    registo = ImportLog(company_id=ctx.company_id, user_id=ctx.utilizador.id, entidade=entidade,
                        ficheiro=ficheiro[:255], estado=estado, linhas=linhas, criados=criados,
                        erros=[e.model_dump() for e in erros] or None)
    db.add(registo)
    db.flush()
    registo_id = registo.id
    if commit:
        db.commit()
    return registo_id


def modelo_csv(entidade: str) -> tuple[str, str]:
    """F6-13: cabeçalhos do modelo CSV de cada entidade (primeiro nome de cada coluna)."""
    canonica = _canonica(entidade)
    colunas = [aliases[0] for aliases in ALIASES[canonica].values()] + COLUNAS_EXTRA.get(canonica, [])
    return canonica, ",".join(colunas) + "\n"


def erros_csv(erros: list[dict]) -> str:
    """F6-12: relatório de erros descarregável (linha, mensagem)."""
    saida = io.StringIO()
    escritor = csv.writer(saida, lineterminator="\n")
    escritor.writerow(["linha", "mensagem"])
    for e in erros:
        escritor.writerow([e.get("linha"), e.get("mensagem")])
    return saida.getvalue()
