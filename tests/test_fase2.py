"""Fase 2 do guia de implementação: menu Catálogos e ligação dos formulários às listas."""
from __future__ import annotations

import pytest


@pytest.fixture()
def catalogos(cliente, admin_a):
    resposta = cliente.post("/catalogs/repor-padrao", headers=admin_a)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def _itens(cliente, cabecalhos, tipo):
    resposta = cliente.get(f"/catalogs?tipo={tipo}", headers=cabecalhos)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_f2_01_tipos_e_listas_iniciais(cliente, admin_a, geologo_a, catalogos):
    tipos = {t["tipo"] for t in cliente.get("/catalogs/tipos", headers=geologo_a).json()}
    # F2-03 a F2-09, F2-11 a F2-13
    for tipo in ("mineral", "alteracao", "parametro", "crm", "sistema_coordenadas", "sonda",
                 "empreiteiro", "fase", "categoria", "malha", "condicionante", "correspondencia",
                 "edicao_codigo"):
        assert tipo in tipos
    assert catalogos["criados"] > 0
    # idempotente
    assert cliente.post("/catalogs/repor-padrao", headers=admin_a).json()["criados"] == 0

    minerais = {m["nome"]: m for m in _itens(cliente, geologo_a, "mineral")}
    assert minerais["diamante"]["atributos"]["tipo_commodity"] == "diamante"  # F2-11
    edicoes = _itens(cliente, geologo_a, "edicao_codigo")
    assert any(e["codigo"] == "JORC2012" and e["atributos"]["em_vigor"] for e in edicoes)  # F2-13
    sistemas = {s["codigo"]: s for s in _itens(cliente, geologo_a, "sistema_coordenadas")}
    assert sistemas["UTM33S"]["atributos"]["epsg"] == 32733  # F2-08


def test_f2_14_litologias_de_diamantes(cliente, admin_a, catalogos):
    codigos = {l["codigo"] for l in cliente.get("/lithologies", headers=admin_a).json()}
    assert {"KAL", "CAL", "TKB", "VK", "HK", "GNS", "DOL"} <= codigos


def test_f2_crud_e_validacao_de_atributos(cliente, admin_a, lab_a, catalogos):
    # CRM com valores certificados (F2-07)
    resposta = cliente.post("/catalogs", json={
        "tipo": "crm", "codigo": "OREAS-501d", "nome": "OREAS 501d",
        "atributos": {"fornecedor": "OREAS", "valores": [
            {"parametro": "Cu", "valor": 0.271, "desvio": 0.009, "unidade": "%"}]}}, headers=lab_a)
    assert resposta.status_code == 201, resposta.text

    # campo obrigatório em falta
    resposta = cliente.post("/catalogs", json={"tipo": "mineral", "codigo": "LI", "nome": "lítio"},
                            headers=admin_a)
    assert resposta.status_code == 422
    assert "Tipo de commodity" in resposta.text
    # código repetido
    resposta = cliente.post("/catalogs", json={"tipo": "mineral", "codigo": "CU", "nome": "cobre 2",
                                               "atributos": {"tipo_commodity": "metálica"}}, headers=admin_a)
    assert resposta.status_code == 409


def test_f2_15_mineral_do_projecto_vem_do_catalogo(cliente, criar_projecto, admin_a, catalogos):
    projeto = criar_projecto(mineral="Cobre")
    assert projeto["mineral"] == "cobre"  # normalizado para o nome do catálogo
    resposta = cliente.post("/projects", json={"codigo": "PRJ-X", "nome": "Projecto X", "mineral": "Cu ouro"},
                            headers=admin_a)
    assert resposta.status_code == 422
    assert "catálogo de minerais" in resposta.text

    # não se apaga um mineral em uso
    cobre = next(m for m in _itens(cliente, admin_a, "mineral") if m["nome"] == "cobre")
    assert cliente.delete(f"/catalogs/{cobre['id']}", headers=admin_a).status_code == 409


def test_f2_16_resultado_usa_parametro_metodo_e_unidade_do_catalogo(
        cliente, criar_projecto, criar_laboratorio, admin_a, lab_a, catalogos):
    projeto = criar_projecto()
    laboratorio = criar_laboratorio()
    amostra = cliente.post("/samples", json={"project_id": projeto["id"], "codigo": "AM-CAT"},
                           headers=admin_a).json()
    base = {"sample_id": amostra["id"], "laboratory_id": laboratorio["id"]}

    # método e unidade preenchidos pelo catálogo
    resposta = cliente.post("/assays", json={**base, "parametro": "au", "valor": 1.3}, headers=lab_a)
    assert resposta.status_code == 201, resposta.text
    assert (resposta.json()["parametro"], resposta.json()["metodo"], resposta.json()["unidade"]) == \
        ("Au", "FA-AAS", "g/t")

    # unidade diferente do catálogo é recusada («ppm» vs «g/t»)
    resposta = cliente.post("/assays", json={**base, "parametro": "Cu", "valor": 1, "unidade": "ppm"},
                            headers=lab_a)
    assert resposta.status_code == 422
    assert "Unidade" in resposta.text
    # método fora do catálogo («Au/FRX»)
    resposta = cliente.post("/assays", json={**base, "parametro": "Au", "metodo": "FRX", "valor": 1},
                            headers=lab_a)
    assert resposta.status_code == 422
    # parâmetro inexistente
    resposta = cliente.post("/assays", json={**base, "parametro": "Xx", "valor": 1}, headers=lab_a)
    assert resposta.status_code == 422


def test_f2_05_alteracao_do_intervalo_vem_do_catalogo(cliente, criar_projecto, criar_furo, admin_a, catalogos):
    furo = criar_furo(criar_projecto()["id"], sistema_coordenadas="UTM33S", x=500000.0, y=8900000.0)
    base = f"/drill-holes/{furo['id']}/intervals"
    resposta = cliente.post(base, json={"de": 0, "ate": 10, "alteracao": "silicificação"}, headers=admin_a)
    assert resposta.status_code == 201, resposta.text
    assert resposta.json()["alteracao"] == "Silicificação"
    resposta = cliente.post(base, json={"de": 10, "ate": 20, "alteracao": "qualquer coisa"}, headers=admin_a)
    assert resposta.status_code == 422


def test_f2_perfis_de_sistema_recebem_permissoes_de_catalogos(cliente, admin_a):
    perfis = {p["codigo"]: p for p in cliente.get("/roles", headers=admin_a).json()}
    assert "catalogs:edit" in perfis["geologist"]["permissoes"]
    assert "catalogs:view" in perfis["viewer"]["permissoes"]
    assert "catalogs:edit" not in perfis["viewer"]["permissoes"]
