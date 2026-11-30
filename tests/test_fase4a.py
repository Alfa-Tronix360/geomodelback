"""Fase 4 (parte A): amostras — tipo de commodity, QA/QC, bulk, custódia e lavaria (F4-00 a F4-08, J3, J4, J5)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest


@pytest.fixture()
def diamantes(cliente, admin_a, criar_projecto):
    assert cliente.post("/catalogs/repor-padrao", headers=admin_a).status_code == 200
    return criar_projecto(codigo="PRJ-DIA", nome="Kimberlitos", mineral="diamante")


def _bulk(**extra):
    dados = {"codigo": "BLK-1", "tipo": "volumetrica", "volume_m3": 10, "massa_humida_kg": 26000,
             "massa_seca_kg": 24000}
    dados.update(extra)
    return dados


def _custodia():
    return {"entregue_por": "Técnico A", "recebido_por": "Lavaria B", "data": date.today().isoformat(), "selos": "S-001/S-002"}


def test_f4_00_tipo_de_commodity_e_tipos_de_diamante(cliente, admin_a, criar_projecto, diamantes):
    assert diamantes["tipo_commodity"] == "diamante"
    cobre = criar_projecto(codigo="PRJ-CU", nome="Cobre", mineral="cobre")
    assert cobre["tipo_commodity"] == "metálica"
    # bulk só em projectos de diamantes
    resposta = cliente.post("/samples", headers=admin_a, json={"project_id": cobre["id"], **_bulk()})
    assert resposta.status_code == 422 and "projectos de diamantes" in resposta.text
    # F4-J5: estimativa de diamantes não aceita unidades de metal
    resposta = cliente.post("/resources", headers=admin_a, json={
        "project_id": diamantes["id"], "nome": "E1", "commodity": "Diamante", "volume_m3": 1000, "densidade": 2.4,
        "teor_medio": 25, "unidade_teor": "g/t"})
    assert resposta.status_code == 422 and "ct/100 t" in resposta.text


def test_f4_02_07_bulk_densidade_humidade_e_obrigatorios(cliente, admin_a, diamantes):
    resposta = cliente.post("/samples", headers=admin_a, json={"project_id": diamantes["id"], **_bulk(massa_seca_kg=None)})
    assert resposta.status_code == 422 and "massa seca" in resposta.text
    resposta = cliente.post("/samples", headers=admin_a, json={"project_id": diamantes["id"], **_bulk()})
    assert resposta.status_code == 201, resposta.text
    amostra = resposta.json()
    assert amostra["densidade_aparente"] == 2.4      # 24 t / 10 m³
    assert amostra["humidade_pct"] == pytest.approx(7.69, abs=0.01)
    assert amostra["avisos"] == []
    # F4-J4: densidade fora de 1,8–3,2 → aviso
    resposta = cliente.patch(f"/samples/{amostra['id']}", headers=admin_a, json={"massa_seca_kg": 15000})
    assert any("1,8–3,2" in a for a in resposta.json()["avisos"])
    # minerais indicadores exigem fracção e (superfície) coordenadas
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "MI-1", "tipo": "minerais_indicadores", "fracao_mm": "0,3–2,0"})
    assert resposta.status_code == 422 and "coordenadas" in resposta.text  # F4-03
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "MI-1", "tipo": "minerais_indicadores", "fracao_mm": "0,3–2,0",
        "latitude": -8.4, "longitude": 20.7})
    assert resposta.status_code == 201, resposta.text
    assert resposta.json()["sistema_coordenadas"] == "UTM34S"


def test_f4_04_envio_lote_custodia_e_estados(cliente, admin_a, diamantes):
    amostra = cliente.post("/samples", headers=admin_a, json={"project_id": diamantes["id"], **_bulk()}).json()
    base = f"/samples/{amostra['id']}"
    hoje = date.today().isoformat()
    # enviar sem destino/lote/custódia → recusado
    resposta = cliente.patch(base, headers=admin_a, json={"data_envio": hoje})
    assert resposta.status_code == 422 and "destino" in resposta.text and "selos" in resposta.text
    resposta = cliente.patch(base, headers=admin_a, json={
        "data_envio": hoje, "destino": "lavaria_geologica", "lote": "GR-2026-014", "custodia": _custodia()})
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["estado"] == "enviada"
    assert resposta.json()["custodia"]["selos"] == "S-001/S-002"
    # recepção → recebida (F1-05)
    resposta = cliente.patch(base, headers=admin_a, json={"data_recepcao": hoje})
    assert resposta.json()["estado"] == "recebida"
    # destino externo exige laboratório
    resposta = cliente.patch(base, headers=admin_a, json={"destino": "laboratorio_externo"})
    assert resposta.status_code == 422
    # datas futuras recusadas
    futuro = (date.today() + timedelta(days=3)).isoformat()
    assert cliente.patch(base, headers=admin_a, json={"data_recepcao": futuro}).status_code == 422


def test_f4_01_qaqc(cliente, admin_a, diamantes):
    crm = cliente.post("/catalogs", headers=admin_a, json={
        "tipo": "crm", "codigo": "OREAS-45", "nome": "OREAS 45",
        "atributos": {"valores": [{"parametro": "Cu", "valor": 0.07, "desvio": 0.004, "unidade": "%"}]}}).json()
    original = cliente.post("/samples", headers=admin_a, json={"project_id": diamantes["id"], "codigo": "N-1", "tipo": "rocha"}).json()
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "STD-1", "tipo": "outro", "qaqc_tipo": "padrao"})
    assert resposta.status_code == 422 and "CRM" in resposta.text
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "STD-1", "tipo": "outro", "qaqc_tipo": "padrao", "crm_id": crm["id"]})
    assert resposta.status_code == 201
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "DUP-1", "tipo": "rocha", "qaqc_tipo": "duplicado",
        "amostra_original_id": original["id"]})
    assert resposta.status_code == 201 and resposta.json()["amostra_original_id"] == original["id"]
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "BLK-0", "tipo": "outro", "qaqc_tipo": "branco"})
    assert resposta.status_code == 201


def test_f4_05_testemunho_so_em_furo_diamantado(cliente, admin_a, criar_furo, diamantes):
    rc = criar_furo(diamantes["id"], "RC-1", tipo="rc", sistema_coordenadas="UTM34S", x=400000.0, y=9100000.0)
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "drill_hole_id": rc["id"], "codigo": "T-1", "tipo": "testemunho", "de": 1, "ate": 2})
    assert resposta.status_code == 422 and "diamantados" in resposta.text
    dd = criar_furo(diamantes["id"], "DD-1", sistema_coordenadas="UTM34S", x=400100.0, y=9100000.0)
    resposta = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "drill_hole_id": dd["id"], "codigo": "T-1", "tipo": "testemunho", "de": 1, "ate": 2})
    assert resposta.status_code == 201


def test_f4_08_processamento_em_lavaria(cliente, admin_a, diamantes):
    amostra = cliente.post("/samples", headers=admin_a, json={"project_id": diamantes["id"], **_bulk()}).json()
    base = f"/samples/{amostra['id']}/processing"
    hoje = date.today().isoformat()
    resposta = cliente.post(base, headers=admin_a, json={
        "data_entrada": hoje, "data_tratamento": hoje, "massa_tratada_t": 23.5, "corte_inferior_mm": 1.0,
        "corte_superior_mm": 32, "metodo_concentracao": "DMS", "massa_concentrado_kg": 47})
    assert resposta.status_code == 201, resposta.text
    p = resposta.json()
    assert p["rendimento_pct"] == 0.2  # 47 kg / 23 500 kg
    assert cliente.get(f"/samples/{amostra['id']}", headers=admin_a).json()["estado"] == "recebida"
    # corte superior ≤ inferior: recusado
    assert cliente.post(base, headers=admin_a, json={
        "data_entrada": hoje, "corte_inferior_mm": 5, "corte_superior_mm": 2}).status_code == 422
    # só amostras volumétricas/mini-bulk
    outra = cliente.post("/samples", headers=admin_a, json={"project_id": diamantes["id"], "codigo": "R-1", "tipo": "rocha"}).json()
    assert cliente.post(f"/samples/{outra['id']}/processing", headers=admin_a, json={"data_entrada": hoje}).status_code == 422


def test_f4_j3_alerta_sem_processamento(cliente, admin_a, diamantes):
    antiga = (date.today() - timedelta(days=45)).isoformat()
    amostra = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], **_bulk(data_recolha=antiga)}).json()
    assert any("sem processamento" in a for a in amostra["avisos"])
    alertas = cliente.get("/samples/alertas/lavaria", headers=admin_a).json()
    assert [a["codigo"] for a in alertas] == ["BLK-1"]
    cliente.post(f"/samples/{amostra['id']}/processing", headers=admin_a, json={"data_entrada": date.today().isoformat()})
    assert cliente.get("/samples/alertas/lavaria", headers=admin_a).json() == []
