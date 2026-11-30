"""Catálogos (dados mestre) — Fase 2 do guia de implementação.

Um só lugar para gerir as listas usadas em todos os formulários (F2-01). Cada tipo de catálogo
define os seus campos próprios em ``TIPOS``; o frontend lê esta definição para desenhar o
formulário, por isso acrescentar um campo é só mudar aqui.

Litologias (F2-04) e laboratórios (F2-10) continuam nas suas tabelas próprias e aparecem no mesmo
menu Catálogos.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CatalogItem, Lithology

METODOLOGIAS = ["GKZ", "JORC", "SAMREC", "NI 43-101"]

# ---------------------------------------------------------------- definição dos tipos
# campo: chave, rótulo, tipo (texto | numero | inteiro | lista | booleano | valores_crm), obrigatório
TIPOS: dict[str, dict[str, Any]] = {
    "mineral": {
        "rotulo": "Minerais / commodities", "id_guia": "F2-03, F2-11",
        "descricao": "Lista única usada no filtro e no formulário de projectos. O tipo de commodity "
                     "activa campos próprios (ex.: camada de diamantes).",
        "campos": [
            {"chave": "tipo_commodity", "rotulo": "Tipo de commodity", "tipo": "lista",
             "opcoes": ["metálica", "diamante", "industrial"], "obrigatorio": True},
            {"chave": "simbolo", "rotulo": "Símbolo", "tipo": "texto"},
        ],
    },
    "alteracao": {
        "rotulo": "Tipos de alteração", "id_guia": "F2-05",
        "descricao": "Usados na descrição dos intervalos geológicos.",
        "campos": [],
    },
    "parametro": {
        "rotulo": "Parâmetros analíticos", "id_guia": "F2-06, F2-16",
        "descricao": "Parâmetro + método + unidade + limite de detecção. Os resultados laboratoriais "
                     "só aceitam combinações desta lista (evita «Au/FRX», «ppm» vs «g/t» misturados).",
        "campos": [
            {"chave": "parametro", "rotulo": "Parâmetro", "tipo": "texto", "obrigatorio": True},
            {"chave": "metodo", "rotulo": "Método", "tipo": "texto", "obrigatorio": True},
            {"chave": "unidade", "rotulo": "Unidade", "tipo": "texto", "obrigatorio": True},
            {"chave": "limite_deteccao", "rotulo": "Limite de detecção", "tipo": "numero"},
        ],
    },
    "crm": {
        "rotulo": "Padrões CRM", "id_guia": "F2-07",
        "descricao": "Materiais de referência certificados, com os valores certificados por parâmetro.",
        "campos": [
            {"chave": "fornecedor", "rotulo": "Fornecedor", "tipo": "texto"},
            {"chave": "valores", "rotulo": "Valores certificados", "tipo": "valores_crm"},
        ],
    },
    "sistema_coordenadas": {
        "rotulo": "Sistemas de coordenadas", "id_guia": "F2-08",
        "descricao": "Sistemas aceites nos furos, amostras e geometrias (ex.: WGS84 / UTM 33S).",
        "campos": [
            {"chave": "epsg", "rotulo": "Código EPSG", "tipo": "inteiro", "obrigatorio": True},
            {"chave": "datum", "rotulo": "Datum", "tipo": "texto"},
            {"chave": "zona", "rotulo": "Zona UTM", "tipo": "texto"},
        ],
    },
    "sonda": {
        "rotulo": "Sondas", "id_guia": "F2-09",
        "descricao": "Equipamentos de perfuração.",
        "campos": [
            {"chave": "empreiteiro", "rotulo": "Empreiteiro", "tipo": "catalogo", "catalogo": "empreiteiro"},
            {"chave": "tipo_sonda", "rotulo": "Tipo", "tipo": "lista",
             "opcoes": ["diamantada", "RC", "percussão", "rotativa", "trado", "outra"]},
        ],
    },
    "empreiteiro": {
        "rotulo": "Empreiteiros", "id_guia": "F2-09",
        "descricao": "Empresas de sondagem e serviços.",
        "campos": [
            {"chave": "contacto", "rotulo": "Contacto", "tipo": "texto"},
            {"chave": "nif", "rotulo": "NIF", "tipo": "texto"},
        ],
    },
    "fase": {
        "rotulo": "Fases dos trabalhos", "id_guia": "F2-12",
        "descricao": "Fases por metodologia (§5B.B), com a equivalência aproximada.",
        "campos": [
            {"chave": "metodologia", "rotulo": "Metodologia", "tipo": "lista", "opcoes": METODOLOGIAS,
             "obrigatorio": True},
            {"chave": "equivalencia", "rotulo": "Equivalência (JORC/SAMREC)", "tipo": "texto"},
            {"chave": "resultado_tipico", "rotulo": "Resultado típico", "tipo": "texto"},
        ],
    },
    "entregavel": {
        "rotulo": "Entregáveis por fase", "id_guia": "F5-11",
        "descricao": "Lista configurável de entregáveis de cada fase. O projecto só passa de fase quando os "
                     "entregáveis obrigatórios estão fechados ou justificados (F5-12).",
        "campos": [
            {"chave": "fase", "rotulo": "Fase (código)", "tipo": "texto", "obrigatorio": True},
            {"chave": "obrigatorio", "rotulo": "Obrigatório para passar de fase", "tipo": "booleano"},
        ],
    },
    "categoria": {
        "rotulo": "Categorias de recursos", "id_guia": "F2-12",
        "descricao": "Categorias por metodologia (GKZ: P3…A; JORC/SAMREC: Inferido, Indicado, Medido).",
        "campos": [
            {"chave": "metodologia", "rotulo": "Metodologia", "tipo": "lista", "opcoes": METODOLOGIAS,
             "obrigatorio": True},
            {"chave": "e_recurso", "rotulo": "Conta como recurso", "tipo": "booleano"},
        ],
    },
    "malha": {
        "rotulo": "Tabelas de malha", "id_guia": "F2-12",
        "descricao": "Espaçamento de sondagem exigido por categoria e grupo de complexidade.",
        "campos": [
            {"chave": "metodologia", "rotulo": "Metodologia", "tipo": "lista", "opcoes": METODOLOGIAS,
             "obrigatorio": True},
            {"chave": "categoria", "rotulo": "Categoria", "tipo": "texto", "obrigatorio": True},
            {"chave": "grupo_complexidade", "rotulo": "Grupo de complexidade", "tipo": "lista",
             "opcoes": ["I", "II", "III", "IV"]},
            {"chave": "espacamento_m", "rotulo": "Espaçamento (m)", "tipo": "texto", "obrigatorio": True},
        ],
    },
    "condicionante": {
        "rotulo": "Condicionantes", "id_guia": "F2-12",
        "descricao": "Parâmetros das condicionantes (кондиции) usados na classificação.",
        "campos": [
            {"chave": "unidade", "rotulo": "Unidade", "tipo": "texto"},
        ],
    },
    "correspondencia": {
        "rotulo": "Correspondências entre categorias", "id_guia": "F2-12",
        "descricao": "Correspondência sugerida (nunca automática) entre categorias de metodologias.",
        "campos": [
            {"chave": "de_metodologia", "rotulo": "De (metodologia)", "tipo": "lista", "opcoes": METODOLOGIAS,
             "obrigatorio": True},
            {"chave": "de_categoria", "rotulo": "De (categoria)", "tipo": "texto", "obrigatorio": True},
            {"chave": "para_metodologia", "rotulo": "Para (metodologia)", "tipo": "lista",
             "opcoes": METODOLOGIAS, "obrigatorio": True},
            {"chave": "para_categoria", "rotulo": "Para (categoria)", "tipo": "texto", "obrigatorio": True},
        ],
    },
    "edicao_codigo": {
        "rotulo": "Edições do código de reporte", "id_guia": "F2-13",
        "descricao": "A edição do código JORC/SAMREC é um campo de catálogo, não um valor fixo.",
        "campos": [
            {"chave": "norma", "rotulo": "Norma", "tipo": "lista", "opcoes": ["JORC", "SAMREC", "NI 43-101"],
             "obrigatorio": True},
            {"chave": "ano", "rotulo": "Ano", "tipo": "inteiro"},
            {"chave": "em_vigor", "rotulo": "Em vigor", "tipo": "booleano"},
        ],
    },
}


def validar_atributos(db: Session, company_id: str, tipo: str, atributos: dict | None) -> dict:
    """Confere e normaliza os campos próprios de um tipo. Lança ValueError com mensagem legível."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo de catálogo desconhecido: {tipo}")
    atributos = dict(atributos or {})
    limpos: dict[str, Any] = {}
    for campo in TIPOS[tipo]["campos"]:
        chave, rotulo = campo["chave"], campo["rotulo"]
        valor = atributos.get(chave)
        if isinstance(valor, str):
            valor = valor.strip()
        if valor in (None, "", []):
            if campo.get("obrigatorio"):
                raise ValueError(f"O campo «{rotulo}» é obrigatório")
            continue
        tipo_campo = campo["tipo"]
        if tipo_campo in ("numero", "inteiro"):
            try:
                valor = int(valor) if tipo_campo == "inteiro" else float(valor)
            except (TypeError, ValueError):
                raise ValueError(f"«{rotulo}» tem de ser um número")
        elif tipo_campo == "lista" and valor not in campo["opcoes"]:
            raise ValueError(f"«{rotulo}» tem de ser um de: {', '.join(campo['opcoes'])}")
        elif tipo_campo == "booleano":
            valor = bool(valor)
        elif tipo_campo == "catalogo":
            if not _existe(db, company_id, campo["catalogo"], valor):
                raise ValueError(f"«{rotulo}» não existe no catálogo {TIPOS[campo['catalogo']]['rotulo']}")
        elif tipo_campo == "valores_crm":
            valor = _validar_valores_crm(valor)
        limpos[chave] = valor
    return limpos


def _validar_valores_crm(valores: Any) -> list[dict]:
    if not isinstance(valores, list):
        raise ValueError("Valores certificados: indique uma lista de parâmetros")
    limpos = []
    for linha in valores:
        if not isinstance(linha, dict) or not str(linha.get("parametro") or "").strip():
            raise ValueError("Valores certificados: cada linha precisa do parâmetro")
        try:
            valor = float(linha["valor"])
            desvio = float(linha["desvio"]) if linha.get("desvio") not in (None, "") else None
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"Valores certificados: valor inválido para {linha.get('parametro')}")
        unidade = str(linha.get("unidade") or "").strip()
        if not unidade:
            raise ValueError(f"Valores certificados: indique a unidade de {linha['parametro']}")
        limpos.append({"parametro": str(linha["parametro"]).strip(), "valor": valor,
                       "desvio": desvio, "unidade": unidade})
    return limpos


def _existe(db: Session, company_id: str, tipo: str, nome_ou_codigo: str) -> bool:
    alvo = nome_ou_codigo.strip().lower()
    return db.scalar(select(func.count()).select_from(CatalogItem).where(
        CatalogItem.company_id == company_id, CatalogItem.tipo == tipo,
        (func.lower(CatalogItem.nome) == alvo) | (func.lower(CatalogItem.codigo) == alvo))) > 0


def itens(db: Session, company_id: str, tipo: str, so_activos: bool = True) -> list[CatalogItem]:
    consulta = select(CatalogItem).where(CatalogItem.company_id == company_id, CatalogItem.tipo == tipo)
    if so_activos:
        consulta = consulta.where(CatalogItem.activo.is_(True))
    return list(db.scalars(consulta.order_by(CatalogItem.ordem, CatalogItem.nome)))


# ---------------------------------------------------------------- ligação dos formulários às listas
def normalizar_mineral(db: Session, company_id: str, mineral: str | None) -> str | None:
    """F2-15: o mineral do projecto tem de existir no catálogo (devolve o nome do catálogo)."""
    if mineral is None or not mineral.strip():
        return None
    minerais = itens(db, company_id, "mineral")
    if not minerais:  # empresa sem catálogo: aceita texto (compatibilidade)
        return mineral.strip()
    alvo = mineral.strip().lower()
    for item in minerais:
        if alvo in (item.nome.lower(), item.codigo.lower(), str((item.atributos or {}).get("simbolo", "")).lower()):
            return item.nome
    raise ValueError(f"Mineral «{mineral}» não está no catálogo de minerais. "
                     "Acrescente-o em Catálogos › Minerais ou escolha um da lista.")


def tipo_commodity(db: Session, company_id: str, mineral: str | None) -> str | None:
    if not mineral:
        return None
    alvo = mineral.strip().lower()
    for item in itens(db, company_id, "mineral", so_activos=False):
        if alvo in (item.nome.lower(), item.codigo.lower()):
            return (item.atributos or {}).get("tipo_commodity")
    return None


def resolver_parametro(db: Session, company_id: str, parametro: str, metodo: str | None,
                       unidade: str | None, limite_deteccao: float | None) -> dict:
    """F2-16: parâmetro, método e unidade vêm do catálogo, não de texto livre.

    - o parâmetro tem de existir no catálogo;
    - com um só método para o parâmetro, o método é preenchido; com vários, tem de ser indicado;
    - a unidade e o limite de detecção vêm do catálogo; uma unidade diferente é recusada.
    Empresas sem catálogo de parâmetros continuam a aceitar texto livre.
    """
    entradas = itens(db, company_id, "parametro")
    if not entradas:
        if not unidade:
            raise ValueError("Indique a unidade do resultado")
        return {"parametro": parametro, "metodo": metodo, "unidade": unidade,
                "limite_deteccao": limite_deteccao}
    alvo = parametro.strip().lower()
    candidatos = [e for e in entradas if str(e.atributos.get("parametro", "")).lower() == alvo]
    if not candidatos:
        aceites = sorted({e.atributos.get("parametro") for e in entradas})
        raise ValueError(f"Parâmetro «{parametro}» não está no catálogo de parâmetros analíticos "
                         f"({', '.join(aceites)})")
    if metodo:
        escolhidos = [e for e in candidatos
                      if str(e.atributos.get("metodo", "")).lower() == metodo.strip().lower()
                      or e.codigo.lower() == metodo.strip().lower()]
        if not escolhidos:
            metodos = ", ".join(e.atributos.get("metodo") for e in candidatos)
            raise ValueError(f"Método «{metodo}» não está catalogado para {parametro} ({metodos})")
    elif len(candidatos) == 1:
        escolhidos = candidatos
    else:
        metodos = ", ".join(e.atributos.get("metodo") for e in candidatos)
        raise ValueError(f"Indique o método de {parametro}: {metodos}")
    entrada = escolhidos[0]
    unidade_cat = entrada.atributos["unidade"]
    if unidade and unidade.strip().lower() != unidade_cat.lower():
        raise ValueError(f"Unidade «{unidade}» não corresponde ao catálogo: {entrada.atributos['parametro']} "
                         f"por {entrada.atributos['metodo']} é em {unidade_cat}")
    ld = entrada.atributos.get("limite_deteccao")
    return {"parametro": entrada.atributos["parametro"], "metodo": entrada.atributos["metodo"],
            "unidade": unidade_cat, "limite_deteccao": ld if ld is not None else limite_deteccao}


def validar_alteracao(db: Session, company_id: str, alteracao: str | None) -> str | None:
    if alteracao is None or not alteracao.strip():
        return None
    lista = itens(db, company_id, "alteracao")
    if not lista:
        return alteracao.strip()
    alvo = alteracao.strip().lower()
    for item in lista:
        if alvo in (item.nome.lower(), item.codigo.lower()):
            return item.nome
    raise ValueError(f"Alteração «{alteracao}» não está no catálogo de tipos de alteração")


def validar_lista(db: Session, company_id: str, tipo: str, valor: str | None, rotulo: str) -> str | None:
    """Valor de um formulário ligado a uma lista do catálogo: aceita o código ou o nome e devolve o nome.

    Sem itens no catálogo dessa lista, o texto é aceite como está (a empresa ainda não a configurou).
    """
    if valor is None or not str(valor).strip():
        return None
    lista = itens(db, company_id, tipo)
    if not lista:
        return str(valor).strip()
    alvo = str(valor).strip().lower()
    for item in lista:
        if alvo in (item.nome.lower(), item.codigo.lower()):
            return item.nome
    raise ValueError(f"«{valor}» não está no catálogo de {rotulo}")


# ---------------------------------------------------------------- sementes por empresa
def _m(codigo, nome, tipo_commodity, simbolo=None):
    return codigo, nome, {"tipo_commodity": tipo_commodity, **({"simbolo": simbolo} if simbolo else {})}


# §5B.B — fases para JORC/SAMREC/NI 43-101 (coluna «equivalência aproximada»)
FASES_JORC = [
    ("JORC-1", "Exploração regional", {"metodologia": "JORC", "equivalencia": "Levantamento geológico regional",
                                       "resultado_tipico": "Zonas favoráveis"}),
    ("JORC-2", "Exploração / teste de alvos", {"metodologia": "JORC", "equivalencia": "Prospecção",
                                               "resultado_tipico": "Anomalias testadas; Exploration Target"}),
    ("JORC-3", "Avaliação / estudo de escopo", {"metodologia": "JORC", "equivalencia": "Avaliação",
                                                "resultado_tipico": "Recursos Inferidos/Indicados"}),
    ("JORC-4", "Pré-viabilidade", {"metodologia": "JORC", "equivalencia": "Exploração detalhada",
                                   "resultado_tipico": "Indicados/Medidos; Reservas Prováveis"}),
    ("JORC-5", "Viabilidade", {"metodologia": "JORC", "equivalencia": "Exploração detalhada",
                               "resultado_tipico": "Medidos; Reservas Provadas/Prováveis"}),
    ("JORC-6", "Controlo de teores / reconciliação", {"metodologia": "JORC", "equivalencia": "Exploração em produção",
                                                      "resultado_tipico": "Reconciliação com a produção"}),
]

SEMENTES: dict[str, list[tuple[str, str, dict]]] = {
    # nomes iguais à lista usada até à Fase 1, para os projectos existentes continuarem válidos
    "mineral": [
        _m("CU", "cobre", "metálica", "Cu"), _m("AU", "ouro", "metálica", "Au"),
        _m("FE", "ferro", "metálica", "Fe"), _m("DIA", "diamante", "diamante"),
        _m("MN", "manganês", "metálica", "Mn"), _m("GRF", "grafite", "industrial"),
        _m("FOS", "fosfato", "industrial"), _m("U", "urânio", "metálica", "U"),
        _m("NI", "níquel", "metálica", "Ni"), _m("ZN", "zinco", "metálica", "Zn"),
    ],
    "alteracao": [
        ("SIL", "Silicificação", {}), ("SER", "Sericitização", {}), ("CLO", "Cloritização", {}),
        ("CAR", "Carbonatação", {}), ("ARG", "Argilização", {}), ("POT", "Potássica", {}),
        ("PRO", "Propilítica", {}), ("SRP", "Serpentinização", {}), ("OXI", "Oxidação / laterização", {}),
    ],
    "parametro": [
        ("CU-ICP", "Cu — ICP-OES", {"parametro": "Cu", "metodo": "ICP-OES", "unidade": "%"}),
        ("AU-FA", "Au — Fire assay (FA-AAS)", {"parametro": "Au", "metodo": "FA-AAS", "unidade": "g/t"}),
        ("AG-ICP", "Ag — ICP-OES", {"parametro": "Ag", "metodo": "ICP-OES", "unidade": "g/t"}),
        ("FE-FRX", "Fe — FRX", {"parametro": "Fe", "metodo": "FRX", "unidade": "%"}),
        ("MN-FRX", "Mn — FRX", {"parametro": "Mn", "metodo": "FRX", "unidade": "%"}),
        ("ZN-ICP", "Zn — ICP-OES", {"parametro": "Zn", "metodo": "ICP-OES", "unidade": "ppm"}),
        ("PB-ICP", "Pb — ICP-OES", {"parametro": "Pb", "metodo": "ICP-OES", "unidade": "ppm"}),
        ("NI-ICP", "Ni — ICP-OES", {"parametro": "Ni", "metodo": "ICP-OES", "unidade": "ppm"}),
        ("CO-ICP", "Co — ICP-OES", {"parametro": "Co", "metodo": "ICP-OES", "unidade": "ppm"}),
    ],
    # Angola fica nos fusos UTM 32S a 35S
    "sistema_coordenadas": [
        ("WGS84", "WGS 84 (geográficas)", {"epsg": 4326, "datum": "WGS 84"}),
        ("UTM32S", "WGS 84 / UTM 32S", {"epsg": 32732, "datum": "WGS 84", "zona": "32S"}),
        ("UTM33S", "WGS 84 / UTM 33S", {"epsg": 32733, "datum": "WGS 84", "zona": "33S"}),
        ("UTM34S", "WGS 84 / UTM 34S", {"epsg": 32734, "datum": "WGS 84", "zona": "34S"}),
        ("UTM35S", "WGS 84 / UTM 35S", {"epsg": 32735, "datum": "WGS 84", "zona": "35S"}),
    ],
    # §5B.B — fases da metodologia russa e equivalência aproximada
    "fase": [
        ("GKZ-1", "Levantamento geológico regional", {"metodologia": "GKZ", "equivalencia": "Exploração regional",
                                                     "resultado_tipico": "Zonas favoráveis, recursos P3"}),
        ("GKZ-2", "Prospecção (поисковые работы)", {"metodologia": "GKZ", "equivalencia": "Exploração / teste de alvos",
                                                   "resultado_tipico": "Anomalias testadas, recursos P2–P1"}),
        ("GKZ-3", "Avaliação (оценочные работы)", {"metodologia": "GKZ", "equivalencia": "Avaliação / estudo de escopo",
                                                  "resultado_tipico": "Reservas C2 (+C1); recursos Inferidos/Indicados"}),
        ("GKZ-4", "Exploração detalhada (разведка)", {"metodologia": "GKZ", "equivalencia": "Pré-viabilidade / viabilidade",
                                                     "resultado_tipico": "C1, B (A); Indicados/Medidos"}),
        ("GKZ-5", "Exploração em produção (эксплуатационная разведка)",
         {"metodologia": "GKZ", "equivalencia": "Controlo de teores / reconciliação",
          "resultado_tipico": "Actualização de reservas e reconciliação com a produção"}),

        *FASES_JORC,
    ],
    # F5-11 — entregáveis por fase (exemplos do guia; configuráveis no menu Catálogos)
    "entregavel": [
        ("GKZ-1-MAPA", "Mapa geológico regional (1:200 000 – 1:50 000)", {"fase": "GKZ-1", "obrigatorio": True}),
        ("GKZ-1-REL", "Relatório da fase entregue", {"fase": "GKZ-1", "obrigatorio": True}),
        ("GKZ-2-MAPA", "Mapa geológico à escala exigida (1:25 000 – 1:10 000)", {"fase": "GKZ-2", "obrigatorio": True}),
        ("GKZ-2-ANOM", "Anomalias testadas", {"fase": "GKZ-2", "obrigatorio": True}),
        ("GKZ-2-PROG", "Recursos prognósticos P2–P1 avaliados", {"fase": "GKZ-2", "obrigatorio": False}),
        ("GKZ-2-REL", "Relatório da fase entregue", {"fase": "GKZ-2", "obrigatorio": True}),
        ("GKZ-3-MALHA", "Malha de avaliação concluída", {"fase": "GKZ-3", "obrigatorio": True}),
        ("GKZ-3-COND", "Condicionantes temporárias aprovadas", {"fase": "GKZ-3", "obrigatorio": True}),
        ("GKZ-3-CALC", "Cálculo de reservas C2 (+C1)", {"fase": "GKZ-3", "obrigatorio": True}),
        ("GKZ-3-REL", "Relatório da fase entregue", {"fase": "GKZ-3", "obrigatorio": True}),
        ("GKZ-4-MALHA", "Malha de exploração detalhada concluída", {"fase": "GKZ-4", "obrigatorio": True}),
        ("GKZ-4-COND", "Condicionantes permanentes aprovadas", {"fase": "GKZ-4", "obrigatorio": True}),
        ("GKZ-4-COM", "Cálculo de reservas aprovado pela comissão de reservas", {"fase": "GKZ-4", "obrigatorio": True}),
        ("GKZ-4-REL", "Relatório da fase entregue", {"fase": "GKZ-4", "obrigatorio": True}),
        ("GKZ-5-REC", "Reconciliação com a produção", {"fase": "GKZ-5", "obrigatorio": True}),
        ("JORC-1-MAPA", "Mapa geológico regional e zonas favoráveis", {"fase": "JORC-1", "obrigatorio": True}),
        ("JORC-2-ALVOS", "Alvos testados", {"fase": "JORC-2", "obrigatorio": True}),
        ("JORC-2-REL", "Relatório de resultados de exploração (Table 1, secções 1–2)", {"fase": "JORC-2", "obrigatorio": True}),
        ("JORC-3-QAQC", "QA/QC aprovado", {"fase": "JORC-3", "obrigatorio": True}),
        ("JORC-3-DECL", "Declaração de recursos assinada pela Pessoa Competente (Table 1, secções 1–3)",
         {"fase": "JORC-3", "obrigatorio": True}),
        ("JORC-4-MALHA", "Malha de sondagem para Indicado/Medido concluída", {"fase": "JORC-4", "obrigatorio": True}),
        ("JORC-4-EST", "Estudo de pré-viabilidade entregue", {"fase": "JORC-4", "obrigatorio": True}),
        ("JORC-5-EST", "Estudo de viabilidade entregue (Table 1, secção 4)", {"fase": "JORC-5", "obrigatorio": True}),
        ("JORC-6-REC", "Reconciliação com a produção", {"fase": "JORC-6", "obrigatorio": True}),
    ],
    # F5-15 — malha por categoria e grupo de complexidade (valores de exemplo, a confirmar pela Geóloga)
    "malha": [
        (f"GKZ-{grupo}-{cat}", f"Grupo {grupo} — {cat}",
         {"metodologia": "GKZ", "categoria": cat, "grupo_complexidade": grupo, "espacamento_m": esp})
        for grupo, linhas in (("I", (("A", "50"), ("B", "100"), ("C1", "200"), ("C2", "400"))),
                              ("II", (("B", "50"), ("C1", "100"), ("C2", "200"))),
                              ("III", (("C1", "50"), ("C2", "100"))),
                              ("IV", (("C2", "50"),)))
        for cat, esp in linhas
    ],
    "categoria": [
        *[(f"GKZ-{c}", c, {"metodologia": "GKZ", "e_recurso": c not in ("P3", "P2", "P1")})
          for c in ("P3", "P2", "P1", "C2", "C1", "B", "A")],
        *[(f"{norma.replace(' ', '')}-{codigo}", nome, {"metodologia": norma, "e_recurso": codigo != "ET"})
          for norma in ("JORC", "SAMREC", "NI 43-101")
          for codigo, nome in (("ET", "Exploration Target"), ("INF", "Inferido"),
                               ("IND", "Indicado"), ("MED", "Medido"))],
    ],
    # §5B.D — condicionantes da metodologia russa
    "condicionante": [
        ("TC", "Teor de corte", {}), ("TMI", "Teor mínimo industrial", {}),
        ("EMIN", "Espessura mínima", {"unidade": "m"}),
        ("EEST", "Espessura máxima de estéril incluído", {"unidade": "m"}),
        ("CDESC", "Coeficiente de descobertura", {"unidade": "m³/t"}),
    ],
    # §5B.C — correspondência sugerida
    "correspondencia": [
        ("P1-ET", "P1 → Exploration Target", {"de_metodologia": "GKZ", "de_categoria": "P1",
                                              "para_metodologia": "JORC", "para_categoria": "Exploration Target"}),
        ("C2-INF", "C2 → Inferido (em parte Indicado)", {"de_metodologia": "GKZ", "de_categoria": "C2",
                                                         "para_metodologia": "JORC", "para_categoria": "Inferido"}),
        ("C1-IND", "C1 → Indicado", {"de_metodologia": "GKZ", "de_categoria": "C1",
                                     "para_metodologia": "JORC", "para_categoria": "Indicado"}),
        ("B-MED", "B → Medido", {"de_metodologia": "GKZ", "de_categoria": "B",
                                 "para_metodologia": "JORC", "para_categoria": "Medido"}),
        ("A-MED", "A → Medido", {"de_metodologia": "GKZ", "de_categoria": "A",
                                 "para_metodologia": "JORC", "para_categoria": "Medido"}),
    ],
    "edicao_codigo": [
        ("JORC2012", "JORC 2012", {"norma": "JORC", "ano": 2012, "em_vigor": True}),
        ("SAMREC2016", "SAMREC 2016", {"norma": "SAMREC", "ano": 2016, "em_vigor": True}),
        ("NI43101", "NI 43-101", {"norma": "NI 43-101", "em_vigor": True}),
    ],
}

# F2-14 — litologias para diamantes (§5A.B), acrescentadas às que a empresa já tem
LITOLOGIAS_DIAMANTES = [
    ("KAL", "Areias do Kalahari", "#E9D8A6"),
    ("CAL", "Formação Calonda", "#C9A66B"),
    ("LAT", "Laterite", "#B5541C"),
    ("CRA-EPI", "Fácies de cratera — epiclástico", "#9C8AA5"),
    ("CRA-PIR", "Fácies de cratera — piroclastos ressedimentados", "#7D6B91"),
    ("TK", "Tufo kimberlítico", "#6A8D73"),
    ("TKB", "Brecha kimberlítica (TKB)", "#3F6B55"),
    ("VK", "Brecha kimberlítica (VK)", "#2E5A4A"),
    ("HK", "Kimberlito hipabissal (HK)", "#1F3D33"),
    ("GNS", "Gnaisse / encaixante", "#8E8E8E"),
    ("DOL", "Dolerito", "#4B4B4B"),
]


def semear_catalogos(db: Session, company_id: str) -> int:
    """Cria as listas iniciais de uma empresa. Idempotente: só preenche tipos ainda vazios e só
    acrescenta litologias de diamantes cujo código ainda não existe. Devolve quantos itens criou."""
    criados = 0
    existentes = {tipo for (tipo,) in db.execute(
        select(CatalogItem.tipo).where(CatalogItem.company_id == company_id).distinct())}
    for tipo, linhas in SEMENTES.items():
        if tipo in existentes:
            continue
        for ordem, (codigo, nome, atributos) in enumerate(linhas):
            db.add(CatalogItem(company_id=company_id, tipo=tipo, codigo=codigo, nome=nome,
                               ordem=ordem, atributos=atributos))
            criados += 1
    criados += _completar_fases_jorc(db, company_id, existentes)
    codigos = {c.lower() for c in db.scalars(select(Lithology.codigo).where(Lithology.company_id == company_id))}
    for codigo, nome, cor in LITOLOGIAS_DIAMANTES:
        if codigo.lower() not in codigos:
            db.add(Lithology(company_id=company_id, codigo=codigo, nome=nome, cor=cor,
                             descricao="Catálogo de litologias para diamantes (§5A.B)"))
            criados += 1
    db.flush()
    _alinhar_minerais(db, company_id)
    return criados


def _completar_fases_jorc(db: Session, company_id: str, existentes: set[str]) -> int:
    """Fase 5: empresas semeadas antes só têm as fases GKZ — acrescenta as JORC se nenhuma existir."""
    if "fase" not in existentes:
        return 0
    fases = itens(db, company_id, "fase", so_activos=False)
    if any((f.atributos or {}).get("metodologia") != "GKZ" for f in fases):
        return 0
    codigos = {f.codigo for f in fases}
    ordem = len(fases)
    criados = 0
    for codigo, nome, atributos in FASES_JORC:
        if codigo not in codigos:
            db.add(CatalogItem(company_id=company_id, tipo="fase", codigo=codigo, nome=nome, ordem=ordem,
                               atributos=atributos))
            ordem += 1
            criados += 1
    return criados


def _alinhar_minerais(db: Session, company_id: str) -> None:
    """Projectos antigos com o mineral escrito de outra forma («Cobre», «Cu») passam a usar o nome
    do catálogo. Valores sem correspondência ficam como estão (aparecem à parte no filtro)."""
    from app.models import Project
    minerais = itens(db, company_id, "mineral", so_activos=False)
    if not minerais:
        return
    mapa: dict[str, str] = {}
    for item in minerais:
        for chave in (item.nome, item.codigo, (item.atributos or {}).get("simbolo")):
            if chave:
                mapa[str(chave).lower()] = item.nome
    tipos = {item.nome: (item.atributos or {}).get("tipo_commodity") for item in minerais}
    for projecto in db.scalars(select(Project).where(Project.company_id == company_id,
                                                     Project.mineral.is_not(None))):
        nome = mapa.get(projecto.mineral.strip().lower())
        if nome and nome != projecto.mineral:
            projecto.mineral = nome
        # F4-00: tipo de commodity do mineral principal (activa a camada de diamantes)
        tipo = tipos.get(projecto.mineral)
        if tipo != projecto.tipo_commodity:
            projecto.tipo_commodity = tipo


def alinhar_projectos(db: Session, company_id: str) -> None:
    _alinhar_minerais(db, company_id)
