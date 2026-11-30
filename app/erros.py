"""Mensagens de validação em português claro, com o nome do campo como aparece no ecrã.

Em vez de «nome: String should have at least 2 characters», a API devolve
{"campo": "nome", "rotulo": "Nome", "mensagem": "Nome: escreva pelo menos 2 caracteres."}.
O ecrã usa o «rotulo» para assinalar o campo certo no formulário.
"""
from __future__ import annotations

from typing import Any

ROTULOS: dict[str, str] = {
    # comuns
    "nome": "Nome", "codigo": "Código", "descricao": "Descrição", "notas": "Notas", "estado": "Estado",
    "tipo": "Tipo", "email": "E-mail", "senha": "Senha", "senha_actual": "Senha actual", "nova_senha": "Nova senha",
    "telefone": "Telefone", "cor": "Cor", "activo": "Activo", "ordem": "Ordem", "project_id": "Projecto",
    "data_inicio": "Data de início", "data_fim": "Data de fim", "justificacao": "Justificação",
    # projecto
    "mineral": "Mineral principal", "concessao": "Concessão", "pais": "País", "provincia": "Província",
    "municipio": "Município", "area_km2": "Área (km²)", "gestor_id": "Gestor do projecto",
    "geologo_id": "Geólogo responsável", "titular": "Titular do título", "titulo_numero": "Número do título",
    "titulo_validade": "Validade do título", "titulo_entidade": "Entidade emissora", "orcamento_usd": "Orçamento (USD)",
    "metros_planeados": "Metros planeados", "sistema_coordenadas": "Sistema de coordenadas",
    # furo
    "x": "X", "y": "Y", "z": "Z — Cota (m)", "latitude": "Latitude", "longitude": "Longitude",
    "azimute": "Azimute (°)", "inclinacao": "Inclinação (°)", "profundidade_prevista": "Profundidade prevista (m)",
    "profundidade_final": "Profundidade final (m)", "profundidade": "Profundidade (m)", "sonda": "Sonda",
    "empreiteiro": "Empreiteiro", "diametro": "Diâmetro", "custo_usd": "Custo do furo (USD)",
    "motivo_abandono": "Motivo de abandono", "metodo_levantamento": "Levantamento do colar",
    "target_id": "Alvo / anomalia", "metodo": "Método",
    # intervalo
    "de": "De (m)", "ate": "Até (m)", "lithology_id": "Litologia", "alteracao": "Alteração",
    "recuperacao_pct": "Recuperação (%)", "rqd_pct": "RQD (%)", "grau_alteracao": "Grau de alteração",
    "xenolitos_pct": "Xenólitos (%)", "xenolitos_tipo": "Tipo de xenólitos", "dominio": "Domínio",
    "granulometria": "Granulometria", "contacto": "Contacto", "zona_mineralizada": "Zona mineralizada",
    # amostra e resultados
    "drill_hole_id": "Furo associado", "peso_kg": "Peso (kg)", "data_recolha": "Data de recolha",
    "recolhido_por": "Recolhido por", "qaqc_tipo": "Tipo QA/QC", "crm_id": "Padrão CRM", "lote": "Lote",
    "volume_m3": "Volume (m³)", "massa_humida_kg": "Massa húmida (kg)", "massa_seca_kg": "Massa seca (kg)",
    "fracao_mm": "Fracção (mm)", "destino": "Destino", "laboratory_id": "Laboratório", "data_envio": "Data de envio",
    "data_recepcao": "Data de recepção", "sample_id": "Amostra", "parametro": "Parâmetro", "valor": "Valor",
    "unidade": "Unidade", "limite_deteccao": "Limite de detecção", "data_resultado": "Data do resultado",
    "numero_pedras": "Número de pedras", "peso_total_ct": "Peso total (ct)", "maior_pedra_ct": "Maior pedra (ct)",
    "massa_tratada_t": "Massa tratada seca (t)", "corte_inferior_mm": "Corte inferior (mm)",
    "corte_superior_mm": "Corte superior (mm)", "data_entrada": "Data de entrada", "data_tratamento": "Data de tratamento",
    "metodo_concentracao": "Método de concentração", "massa_concentrado_kg": "Massa de concentrado (kg)",
    "contagem_graos": "Contagem de grãos",
    # recursos e modelos
    "commodity": "Commodity", "teor_medio": "Teor médio", "teor_corte": "Teor de corte", "unidade_teor": "Unidade do teor",
    "densidade": "Densidade (t/m³)", "valor_usd_ct": "Valor médio (USD/ct)", "data_referencia": "Data de referência",
    "categoria": "Categoria", "metodologia": "Metodologia principal", "metodologia_secundaria": "Metodologia secundária",
    "classificacao_justificacao": "Justificação da classificação", "model_id": "Modelo geológico",
    "numero_versao": "Número da versão", "formato": "Formato", "software_origem": "Software de origem",
    "ficheiro_url": "URL do ficheiro", "origem": "Origem", "prioridade": "Prioridade", "area_ha": "Área estimada (ha)",
}


def rotulo(campo: str) -> str:
    """Nome do campo como no ecrã; para campos desconhecidos, «volume_total» → «Volume total»."""
    ultimo = campo.split(".")[-1] if campo else ""
    if ultimo.isdigit() and "." in campo:  # ex.: analises.0.cao → «cao (linha 1)»
        partes = campo.split(".")
        return f"{rotulo(partes[-2])} (linha {int(ultimo) + 1})"
    if ultimo in ROTULOS:
        return ROTULOS[ultimo]
    texto = ultimo.replace("_", " ").strip()
    return texto[:1].upper() + texto[1:] if texto else "Formulário"


def _numero(valor: Any) -> str:
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).replace(".", ",")


def texto(erro: dict) -> str:
    """Frase em português para um erro do Pydantic (sem o nome do campo)."""
    tipo = erro.get("type", "")
    ctx = erro.get("ctx") or {}
    msg = str(erro.get("msg", "valor inválido"))
    if tipo == "missing":
        return "é obrigatório."
    if tipo == "string_too_short":
        minimo = ctx.get("min_length", 1)
        return "é obrigatório." if minimo == 1 else f"escreva pelo menos {minimo} caracteres."
    if tipo == "string_too_long":
        return f"escreva no máximo {ctx.get('max_length')} caracteres."
    if tipo in ("greater_than_equal", "greater_than", "less_than_equal", "less_than"):
        limite = _numero(next(iter(ctx.values()), ""))
        return {"greater_than_equal": f"tem de ser maior ou igual a {limite}.",
                "greater_than": f"tem de ser maior do que {limite}.",
                "less_than_equal": f"tem de ser menor ou igual a {limite}.",
                "less_than": f"tem de ser menor do que {limite}."}[tipo]
    if tipo in ("float_parsing", "float_type", "int_parsing", "int_type", "int_from_float", "decimal_parsing"):
        return "escreva um número (use vírgula ou ponto para as casas decimais)."
    if tipo.startswith("date") or tipo.startswith("datetime"):
        return "escreva uma data válida (dia/mês/ano)."
    if tipo in ("bool_parsing", "bool_type"):
        return "escolha sim ou não."
    if tipo == "literal_error":
        esperado = str(ctx.get("expected", "")).replace("'", "")
        return f"escolha uma das opções: {esperado}."
    if tipo in ("enum",):
        return "escolha uma das opções da lista."
    if tipo in ("string_type",):
        return "escreva um texto."
    if tipo == "extra_forbidden":
        return "este campo não é aceite aqui."
    if tipo == "value_error":
        return msg.removeprefix("Value error, ")
    if tipo in ("json_invalid", "model_attributes_type", "dict_type", "list_type"):
        return "o formato dos dados está incorrecto."
    return msg.removeprefix("Value error, ")


def detalhe(erros: list[dict]) -> list[dict]:
    """Lista {campo, rotulo, mensagem} para a resposta 422."""
    saida = []
    for erro in erros:
        campo = ".".join(str(p) for p in erro.get("loc", ()) if p not in ("body", "query", "path"))
        frase = texto(erro)
        if not campo:  # regra do formulário inteiro (model_validator): a frase já é completa
            saida.append({"campo": "corpo", "rotulo": None, "mensagem": frase})
            continue
        nome = rotulo(campo)
        saida.append({"campo": campo, "rotulo": nome, "mensagem": f"{nome}: {frase}"})
    return saida


def em_linha(erros: list[dict]) -> str:
    """Uma só frase (para a importação, que mostra um erro por linha do ficheiro)."""
    return " ".join(d["mensagem"] for d in detalhe(erros))
