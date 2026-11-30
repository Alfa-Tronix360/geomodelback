"""Fase 4 (parte B): <LD, QA/QC por lote, resultados de diamantes e minerais indicadores (F4-09 a F4-15, J1, J2)."""
from __future__ import annotations

from datetime import date

import pytest

HOJE = date.today().isoformat()


@pytest.fixture()
def diamantes(cliente, admin_a, criar_projecto):
    assert cliente.post("/catalogs/repor-padrao", headers=admin_a).status_code == 200
    return criar_projecto(codigo="PRJ-DIA", nome="Kimberlitos", mineral="diamante")


def _bulk(cliente, h, projeto, codigo="BLK-1", volume=10):
    r = cliente.post("/samples", headers=h, json={
        "project_id": projeto["id"], "codigo": codigo, "tipo": "volumetrica", "volume_m3": volume,
        "massa_humida_kg": 26000, "massa_seca_kg": 24000})
    assert r.status_code == 201, r.text
    return r.json()


def _tratar(cliente, h, amostra, massa=24.0, corte=1.0):
    r = cliente.post(f"/samples/{amostra['id']}/processing", headers=h, json={
        "data_entrada": HOJE, "massa_tratada_t": massa, "corte_inferior_mm": corte, "corte_superior_mm": 32})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- F4-10
def test_f4_10_abaixo_do_limite_de_deteccao(cliente, criar_projecto, criar_laboratorio, admin_a, lab_a, diamantes):
    projeto = criar_projecto(codigo="PRJ-CU", nome="Cobre", mineral="cobre")
    lab = criar_laboratorio()
    amostra = cliente.post("/samples", headers=admin_a, json={"project_id": projeto["id"], "codigo": "A1"}).json()
    base = {"sample_id": amostra["id"], "laboratory_id": lab["id"], "parametro": "Au"}
    # «<LD» sem LD conhecido: recusado
    assert cliente.post("/assays", headers=lab_a, json={**base, "abaixo_ld": True}).status_code == 422
    r = cliente.post("/assays", headers=lab_a, json={**base, "abaixo_ld": True, "limite_deteccao": 0.005})
    assert r.status_code == 201, r.text
    assert r.json()["abaixo_ld"] is True and r.json()["valor"] == 0.005
    # valor abaixo do LD fica marcado sozinho
    r = cliente.post("/assays", headers=lab_a, json={**base, "parametro": "Cu", "valor": 0.0005, "limite_deteccao": 0.001})
    assert r.json()["abaixo_ld"] is True


# ---------------------------------------------------------------- F4-11
def test_f4_11_qaqc_por_lote(cliente, criar_laboratorio, admin_a, lab_a, diamantes):
    lab = criar_laboratorio()
    crm = cliente.post("/catalogs", headers=admin_a, json={
        "tipo": "crm", "codigo": "OREAS-501", "nome": "OREAS 501",
        "atributos": {"valores": [{"parametro": "Cu", "valor": 0.27, "desvio": 0.01, "unidade": "%"}]}}).json()
    p = diamantes["id"]

    def amostra(codigo, **extra):
        r = cliente.post("/samples", headers=admin_a, json={"project_id": p, "codigo": codigo, "tipo": "rocha",
                                                            "lote": "L-01", **extra})
        assert r.status_code == 201, r.text
        return r.json()

    def resultado(a, valor, **extra):
        r = cliente.post("/assays", headers=lab_a, json={"sample_id": a["id"], "laboratory_id": lab["id"],
                                                         "parametro": "Cu", "valor": valor, **extra})
        assert r.status_code == 201, r.text

    normal = amostra("N-1")
    resultado(normal, 1.00)
    resultado(amostra("STD-1", tipo="outro", qaqc_tipo="padrao", crm_id=crm["id"]), 0.285)   # z = 1,5 bom
    resultado(amostra("STD-2", tipo="outro", qaqc_tipo="padrao", crm_id=crm["id"]), 0.31)    # z = 4 falha
    resultado(amostra("BR-1", tipo="outro", qaqc_tipo="branco"), 0.0005, limite_deteccao=0.001)
    resultado(amostra("DUP-1", qaqc_tipo="duplicado", amostra_original_id=normal["id"]), 1.10)  # 9,5 %

    lotes = cliente.get(f"/qaqc?project_id={p}", headers=admin_a).json()
    l01 = next(l for l in lotes if l["lote"] == "L-01")
    assert [x["estado"] for x in l01["padroes"]] == ["bom", "falha"]
    assert l01["brancos"][0]["estado"] == "bom"
    assert l01["duplicados"][0]["diferenca_relativa_pct"] == 9.5
    assert l01["falhas"] == 1 and l01["sugestao"] == "rejeitar" and l01["estado"] == "pendente"

    # aprovar com falhas exige justificação; só quem valida decide
    decisao = {"project_id": p, "lote": "L-01", "estado": "aprovado"}
    assert cliente.post("/qaqc/decisao", headers=lab_a, json=decisao).status_code == 422
    assert cliente.post("/qaqc/decisao", headers=lab_a, json={**decisao, "estado": "rejeitado"}).status_code == 200
    assert cliente.get(f"/qaqc?project_id={p}&lote=L-01", headers=admin_a).json()[0]["estado"] == "rejeitado"


# ---------------------------------------------------------------- F4-12, J1, J2
def test_f4_12_resultado_de_diamantes_e_teores(cliente, admin_a, lab_a, diamantes):
    amostra = _bulk(cliente, admin_a, diamantes)
    # sem processamento: teor não calculado (J1)
    r = cliente.post("/diamonds", headers=lab_a, json={"sample_id": amostra["id"], "numero_pedras": 5, "peso_total_ct": 6.0})
    assert r.status_code == 201, r.text
    assert r.json()["teor_ct_100t"] is None and "F4-J1" in r.json()["avisos"][0]
    assert r.json()["teor_ct_m3"] == 0.6  # 6 ct / 10 m³
    cliente.delete(f"/diamonds/{r.json()['id']}", headers=lab_a)

    _tratar(cliente, admin_a, amostra, massa=24.0, corte=1.0)
    r = cliente.post("/diamonds", headers=lab_a, json={
        "sample_id": amostra["id"], "numero_pedras": 5, "peso_total_ct": 6.0, "maior_pedra_ct": 2.1,
        "distribuicao": {"+5": {"pedras": 3, "ct": 1.5}, "+9": {"pedras": 2, "ct": 4.5}},
        "qualidade": {"gema_pct": 40, "industrial_pct": 60}})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["teor_ct_t"] == 0.25 and d["teor_ct_100t"] == 25.0  # 6 ct / 24 t
    assert d["corte_inferior_mm"] == 1.0 and d["avisos"] == []
    assert cliente.get(f"/samples/{amostra['id']}", headers=admin_a).json()["estado"] == "analisada"
    # validações
    assert cliente.post("/diamonds", headers=lab_a, json={"sample_id": amostra["id"], "numero_pedras": 1,
                                                          "peso_total_ct": 1, "distribuicao": {"+30": {"pedras": 1}}}).status_code == 422
    assert cliente.post("/diamonds", headers=lab_a, json={"sample_id": amostra["id"], "numero_pedras": 1,
                                                          "peso_total_ct": 1, "maior_pedra_ct": 2}).status_code == 422

    # J2: outra amostra com corte diferente → aviso de não comparar
    outra = _bulk(cliente, admin_a, diamantes, codigo="BLK-2")
    _tratar(cliente, admin_a, outra, massa=20.0, corte=1.6)
    cliente.post("/diamonds", headers=lab_a, json={"sample_id": outra["id"], "numero_pedras": 2, "peso_total_ct": 3.0})
    resumo = cliente.get(f"/projects/{diamantes['id']}/diamonds/resumo", headers=admin_a).json()
    assert [g["corte_inferior_mm"] for g in resumo["por_corte"]] == [1.0, 1.6]
    assert resumo["por_corte"][0]["teor_medio_ct_100t"] == 25.0
    assert resumo["por_corte"][1]["teor_medio_ct_100t"] == 15.0
    assert "F4-J2" in resumo["avisos"][0]
    assert {c["classe"] for c in resumo["distribuicao"]} == {"+5", "+9"}


# ---------------------------------------------------------------- F4-14 / F4-15
def test_f4_14_minerais_indicadores_e_g10(cliente, admin_a, lab_a, diamantes):
    r = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "MI-1", "tipo": "minerais_indicadores", "fracao_mm": "0,3–2,0",
        "latitude": -8.42, "longitude": 20.72, "massa_seca_kg": 20})
    amostra = r.json()
    r = cliente.post("/indicator-minerals", headers=lab_a, json={
        "sample_id": amostra["id"], "mineral": "granada", "contagem_graos": 12,
        "analises": [{"cr2o3": 8.0, "cao": 3.0, "mgo": 21, "tio2": 0.02},   # G10 (3 < 3,375 + 2)
                     {"cr2o3": 4.0, "cao": 6.0, "mgo": 20, "tio2": 0.3},    # acima da linha
                     {"cr2o3": 0.5, "cao": 4.0}]})                          # baixo Cr
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["abundancia_graos_kg"] == 0.6 and d["abundancia_graos_10kg"] == 6.0  # 12 grãos / 20 kg
    assert [g["classificacao_auto"] for g in d["analises"]] == ["G10", "fora de G10", "baixo Cr"]
    assert d["graos_g10"] == 1 and d["fracao_mm"] == "0,3–2,0"
    # mais grãos analisados do que contados: recusado
    assert cliente.post("/indicator-minerals", headers=lab_a, json={
        "sample_id": amostra["id"], "mineral": "cromite", "contagem_graos": 0, "analises": [{"cr2o3": 50}]}).status_code == 422

    mapa = cliente.get(f"/projects/{diamantes['id']}/indicator-minerals/mapa", headers=admin_a).json()
    assert mapa["pontos"][0]["amostra"] == "MI-1" and mapa["pontos"][0]["graos"] == 12
    assert len(mapa["granadas"]) == 3 and mapa["linha_g10"]["a"] == 3.375
