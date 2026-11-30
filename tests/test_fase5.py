"""Fase 5: classificação de recursos, teor médio, diamantes, metodologias e Table 1 (F5-01 a F5-21)."""
from __future__ import annotations

from datetime import date

import pytest

HOJE = date.today().isoformat()


@pytest.fixture()
def catalogos(cliente, admin_a):
    assert cliente.post("/catalogs/repor-padrao", headers=admin_a).status_code == 200


@pytest.fixture()
def diamantes(cliente, admin_a, criar_projecto, catalogos):
    return criar_projecto(codigo="PRJ-DIA", nome="Kimberlitos", mineral="diamante")


def _estimativa(cliente, h, projeto, **extra):
    dados = {"project_id": projeto["id"], "nome": "Estimativa", "commodity": "Cu", "volume_m3": 1000,
             "densidade": 2.5, "teor_medio": 1.2, "unidade_teor": "%"}
    dados.update(extra)
    r = cliente.post("/resources", headers=h, json=dados)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- F5-06 (teste obrigatório)
def test_f5_06_exemplo_de_verificacao_da_geologa(cliente, admin_a, diamantes):
    """1 000 000 m³ × 2,4 t/m³ = 2 400 000 t; 25 ct/100 t → 600 000 ct; 150 USD/ct → 90 M USD (37,5 USD/t)."""
    e = _estimativa(cliente, admin_a, diamantes, commodity="Diamante", volume_m3=1_000_000, densidade=2.4,
                    teor_medio=25, unidade_teor="ct/100t", corte_inferior_mm=1.0, valor_usd_ct=150,
                    dominio="TKB")
    assert e["tonelagem"] == pytest.approx(2_400_000)
    assert e["quilates"] == pytest.approx(600_000)
    assert e["unidade_metal"] == "ct"
    assert e["valor_usd_total"] == pytest.approx(90_000_000)
    assert e["valor_usd_t"] == pytest.approx(37.5)
    # o mesmo em ct/t
    e2 = _estimativa(cliente, admin_a, diamantes, commodity="Diamante", volume_m3=1_000_000, densidade=2.4,
                     teor_medio=0.25, unidade_teor="ct/t", valor_usd_ct=150)
    assert e2["quilates"] == pytest.approx(600_000) and e2["valor_usd_t"] == pytest.approx(37.5)
    # F5-05: densidade de diamantes fora de 1,8–3,2 dá aviso
    e3 = _estimativa(cliente, admin_a, diamantes, commodity="Diamante", densidade=3.5, teor_medio=10,
                     unidade_teor="ct/100t")
    assert any("1,8–3,2" in a for a in e3["avisos"])


# ---------------------------------------------------------------- F5-01, F5-02, F5-14, F5-17
def test_f5_01_14_17_classificacao_justificada_e_qaqc(cliente, admin_a, criar_projecto, criar_laboratorio,
                                                      lab_a, catalogos):
    projeto = criar_projecto(codigo="PRJ-CU", nome="Cobre", mineral="cobre")
    cliente.patch(f"/projects/{projeto['id']}/metodologia", headers=admin_a, json={"metodologia": "JORC"})
    e = _estimativa(cliente, admin_a, projeto)
    # categoria inválida para a metodologia
    r = cliente.patch(f"/resources/{e['id']}", headers=admin_a, json={"categoria": "C1",
                                                                      "classificacao_justificacao": "x"})
    assert r.status_code == 422 and "não existe em JORC" in r.text
    # sem justificação: recusado
    r = cliente.patch(f"/resources/{e['id']}", headers=admin_a, json={"categoria": "Inferido"})
    assert r.status_code == 422 and "justificação" in r.text
    r = cliente.patch(f"/resources/{e['id']}", headers=admin_a, json={
        "categoria": "Inferido", "classificacao_justificacao": "Malha larga", "data_referencia": HOJE,
        "dominio": "Zona oxidada"})
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["metodologia"] == "JORC" and e["classificacao_por"] and e["classificacao_em"]
    assert e["classificacao_justificacao"] == "Malha larga"
    # F5-17: sem QA/QC aprovado não passa a Indicado
    lab = criar_laboratorio()
    amostra = cliente.post("/samples", headers=admin_a, json={"project_id": projeto["id"], "codigo": "A1",
                                                               "lote": "L-01"}).json()
    assert cliente.post("/assays", headers=lab_a, json={"sample_id": amostra["id"], "laboratory_id": lab["id"],
                                                        "parametro": "Cu", "valor": 1.1, "unidade": "%"}).status_code == 201
    r = cliente.patch(f"/resources/{e['id']}", headers=admin_a, json={
        "categoria": "Indicado", "classificacao_justificacao": "Malha 50 m"})
    assert r.status_code == 422 and "QA/QC" in r.text and "L-01" in r.text
    # lote sem controlos: aprovar exige descrever o controlo
    assert cliente.post("/qaqc/decisao", headers=admin_a, json={
        "project_id": projeto["id"], "lote": "L-01", "estado": "aprovado"}).status_code == 422
    assert cliente.post("/qaqc/decisao", headers=admin_a, json={
        "project_id": projeto["id"], "lote": "L-01", "estado": "aprovado",
        "comentario": "Reanálise externa de 5 % das amostras"}).status_code == 200
    r = cliente.patch(f"/resources/{e['id']}", headers=admin_a, json={
        "categoria": "Indicado", "classificacao_justificacao": "Malha 50 m e QA/QC aprovado"})
    assert r.status_code == 200, r.text
    # filtro por categoria e recursos por classe nos indicadores
    assert cliente.get("/resources?categoria=Indicado", headers=admin_a).json()["total"] == 1
    por_classe = cliente.get("/dashboard", headers=admin_a).json()["recursos_por_categoria"]
    assert any(c["categoria"] == "Indicado" and c["tonelagem"] == 2500 for c in por_classe)


def test_f5_08_14_correspondencia_sugerida_nunca_automatica(cliente, admin_a, criar_projecto, catalogos):
    projeto = criar_projecto(codigo="PRJ-GKZ", nome="Dupla", mineral="cobre")
    r = cliente.patch(f"/projects/{projeto['id']}/metodologia", headers=admin_a,
                      json={"metodologia": "GKZ", "metodologia_secundaria": "JORC", "grupo_complexidade": "II"})
    assert r.status_code == 200, r.text
    s = cliente.get("/resources/apoio/categorias?metodologia=GKZ&categoria=C1&para_metodologia=JORC",
                    headers=admin_a).json()
    assert [x["categoria"] for x in s["sugestoes"]] == ["Indicado"]
    inversa = cliente.get("/resources/apoio/categorias?metodologia=SAMREC&categoria=Medido&para_metodologia=GKZ",
                          headers=admin_a).json()
    assert {x["categoria"] for x in inversa["sugestoes"]} == {"B", "A"}
    e = _estimativa(cliente, admin_a, projeto, categoria="C2", classificacao_justificacao="Avaliação")
    assert e["metodologia"] == "GKZ" and e["categoria_secundaria"] is None  # nunca automática
    c = cliente.get(f"/resources/{e['id']}/classificacao", headers=admin_a).json()
    assert [x["categoria"] for x in c["sugestoes"]] == ["Inferido"]
    assert any(a["codigo"] == "F5-08" for a in c["alertas"])
    r = cliente.patch(f"/resources/{e['id']}", headers=admin_a, json={
        "categoria_secundaria": "Inferido", "classificacao_justificacao": "Correspondência confirmada pela PC"})
    assert r.status_code == 200 and r.json()["metodologia_secundaria"] == "JORC"


# ---------------------------------------------------------------- F5-07 a F5-13
def test_f5_07_13_metodologia_fases_e_entregaveis(cliente, admin_a, criar_projecto, catalogos):
    projeto = criar_projecto(codigo="PRJ-M", nome="Metodologia", mineral="cobre")
    url = f"/projects/{projeto['id']}"
    assert cliente.patch(f"{url}/metodologia", headers=admin_a, json={"grupo_complexidade": "V"}).status_code == 422
    assert cliente.patch(f"{url}/metodologia", headers=admin_a,
                         json={"metodologia": "GKZ", "metodologia_secundaria": "GKZ"}).status_code == 422
    # edição JORC num projecto só GKZ: recusada
    assert cliente.patch(f"{url}/metodologia", headers=admin_a,
                         json={"metodologia": "GKZ", "edicao_codigo": "JORC2012"}).status_code == 422
    r = cliente.patch(f"{url}/metodologia", headers=admin_a, json={
        "metodologia": "GKZ", "metodologia_secundaria": "JORC", "grupo_complexidade": "III",
        "edicao_codigo": "JORC2012", "condicionantes": {"TC": 0.3, "EMIN": 2},
        "pessoa_competente": {"nome": "Ana Silva", "organismo": "AusIMM", "numero_membro": "123456"}})
    assert r.status_code == 200, r.text
    m = r.json()
    assert [f["codigo"] for f in m["fases"]][:2] == ["GKZ-1", "GKZ-2"]
    assert next(c for c in m["condicionantes"] if c["codigo"] == "TC")["valor"] == 0.3
    assert cliente.get(url, headers=admin_a).json()["metodologia"] == "GKZ"

    r = cliente.post(f"{url}/fase", headers=admin_a, json={"fase_codigo": "GKZ-1"})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["fase"]["nome"].startswith("Levantamento") and len(m["entregaveis"]) == 2 and not m["pode_avancar"]
    # F5-12: não passa de fase com entregáveis pendentes
    r = cliente.post(f"{url}/fase", headers=admin_a, json={"fase_codigo": "GKZ-2"})
    assert r.status_code == 422 and "Mapa geológico regional" in r.text
    assert cliente.patch(f"{url}/entregaveis/GKZ-1-MAPA", headers=admin_a,
                         json={"estado": "justificado"}).status_code == 422
    cliente.patch(f"{url}/entregaveis/GKZ-1-MAPA", headers=admin_a, json={"estado": "fechado"})
    r = cliente.patch(f"{url}/entregaveis/GKZ-1-REL", headers=admin_a,
                      json={"estado": "justificado", "justificacao": "Relatório integrado na fase seguinte"})
    assert r.json()["pode_avancar"] is True
    r = cliente.post(f"{url}/fase", headers=admin_a, json={"fase_codigo": "GKZ-2"})
    assert r.status_code == 200 and r.json()["fase_codigo"] == "GKZ-2"
    # voltar atrás exige justificação
    assert cliente.post(f"{url}/fase", headers=admin_a, json={"fase_codigo": "GKZ-1"}).status_code == 422
    # mudar a metodologia limpa a fase que não lhe pertence
    r = cliente.patch(f"{url}/metodologia", headers=admin_a, json={"metodologia": "JORC", "metodologia_secundaria": None})
    assert r.json()["fase_codigo"] is None and r.json()["fases"][0]["codigo"] == "JORC-1"


# ---------------------------------------------------------------- F5-09, F5-15, F5-17 (malha)
def test_f5_15_17_malha_por_categoria_e_grupo(cliente, admin_a, criar_projecto, criar_furo, catalogos):
    projeto = criar_projecto(codigo="PRJ-MALHA", nome="Malha", mineral="cobre")
    url = f"/projects/{projeto['id']}"
    cliente.patch(f"{url}/metodologia", headers=admin_a, json={"metodologia": "GKZ", "grupo_complexidade": "II"})
    for i in range(3):  # furos a 300 m
        criar_furo(projeto["id"], codigo=f"F-{i}", x=500000 + 300 * i, y=8800000, sistema_coordenadas="UTM33S")
    e = _estimativa(cliente, admin_a, projeto, categoria="C2", classificacao_justificacao="Avaliação",
                    data_referencia=HOJE)
    c = cliente.get(f"/resources/{e['id']}/classificacao", headers=admin_a).json()
    assert c["malha_real"]["furos"] == 3 and c["malha_real"]["espacamento_m"] == pytest.approx(300, abs=2)
    assert c["malhas"][0]["exigida"]["espacamento_m"] == 200
    assert any(a["codigo"] == "F5-17-MALHA" and a["nivel"] == "erro" for a in c["alertas"])
    # grupo IV: C1 não é admitida (só C2)
    cliente.patch(f"{url}/metodologia", headers=admin_a, json={"grupo_complexidade": "IV"})
    c = cliente.get(f"/resources/{e['id']}/classificacao", headers=admin_a).json()
    assert c["malhas"][0]["exigida"]["espacamento_m"] == 50


# ---------------------------------------------------------------- F5-04
def test_f5_04_curva_tonelagem_teor(cliente, admin_a, criar_projecto, criar_laboratorio, lab_a):
    projeto = criar_projecto(codigo="PRJ-CURVA", nome="Curva", mineral="Cobre")
    lab = criar_laboratorio()
    for i, valor in enumerate((0.2, 0.6, 1.0, 1.4)):
        a = cliente.post("/samples", headers=admin_a, json={"project_id": projeto["id"], "codigo": f"S{i}",
                                                             "de": 0, "ate": 1}).json()
        assert cliente.post("/assays", headers=lab_a, json={"sample_id": a["id"], "laboratory_id": lab["id"],
                                                            "parametro": "Cu", "valor": valor, "unidade": "%"}).status_code == 201
    e = _estimativa(cliente, admin_a, projeto, volume_m3=4000, densidade=2.5)  # 10 000 t
    curva = cliente.get(f"/resources/{e['id']}/curva?cortes=0;0,5;1,2", headers=admin_a).json()
    linhas = {l["teor_corte"]: l for l in curva["linhas"]}
    assert linhas[0]["tonelagem"] == 10_000 and linhas[0]["teor_medio"] == pytest.approx(0.8)
    assert linhas[0.5]["tonelagem"] == 7_500 and linhas[0.5]["teor_medio"] == pytest.approx(1.0)
    assert linhas[0.5]["metal"] == pytest.approx(75)
    assert linhas[1.2]["proporcao_pct"] == 25
    assert len(cliente.get(f"/resources/{e['id']}/curva", headers=admin_a).json()["linhas"]) == 9


# ---------------------------------------------------------------- F5-05 (apoio ao cálculo)
def test_f5_05_densidade_e_teor_a_partir_das_amostras(cliente, admin_a, diamantes):
    p = diamantes["id"]
    for i, (ct, massa, corte) in enumerate(((6.0, 24.0, 1.0), (2.0, 16.0, 1.0), (9.0, 10.0, 2.0))):
        a = cliente.post("/samples", headers=admin_a, json={
            "project_id": p, "codigo": f"BLK-{i}", "tipo": "volumetrica", "volume_m3": 10,
            "massa_humida_kg": 26000, "massa_seca_kg": 24000}).json()
        proc = cliente.post(f"/samples/{a['id']}/processing", headers=admin_a, json={
            "data_entrada": HOJE, "massa_tratada_t": massa, "corte_inferior_mm": corte}).json()
        assert cliente.post("/diamonds", headers=admin_a, json={
            "sample_id": a["id"], "processing_id": proc["id"], "numero_pedras": 3,
            "peso_total_ct": ct}).status_code == 201
    s = cliente.get(f"/resources/apoio/diamantes?project_id={p}", headers=admin_a).json()
    assert s["densidade"] == 2.4 and len(s["cortes"]) == 2 and s["teor_medio_ct_100t"] is None
    assert any("cortes inferiores diferentes" in a for a in s["avisos"])
    s = cliente.get(f"/resources/apoio/diamantes?project_id={p}&corte_inferior_mm=1", headers=admin_a).json()
    assert s["teor_medio_ct_100t"] == 20.0  # (6 + 2) ct ÷ (24 + 16) t × 100 — ponderado pela massa


# ---------------------------------------------------------------- F5-18 a F5-20
def test_f5_18_20_table1_jorc_e_samrec(cliente, admin_a, diamantes):
    e = _estimativa(cliente, admin_a, diamantes, commodity="Diamante", volume_m3=1000, densidade=2.4,
                    teor_medio=25, unidade_teor="ct/100t", valor_usd_ct=150)
    t = cliente.get(f"/resources/{e['id']}/table1", headers=admin_a).json()
    assert t["norma"] == "JORC" and [s["titulo"][:2] for s in t["seccoes"]] == ["1.", "2.", "3.", "4.", "5."]
    diam = t["seccoes"][4]["criterios"]
    assert next(c for c in diam if c["codigo"] == "avaliacao")["dados"].startswith("150 USD/ct")
    assert t["seccoes"][3]["criterios"][0]["estado_sugerido"] == "nao_aplicavel"
    assert any(l["codigo"] == "corte" for l in t["lacunas"])  # sem corte inferior
    # parcial sem comentário: recusado
    r = cliente.put(f"/resources/{e['id']}/table1", headers=admin_a,
                    json={"norma": "JORC", "criterios": {"corte": {"estado": "parcial"}}})
    assert r.status_code == 422
    r = cliente.put(f"/resources/{e['id']}/table1", headers=admin_a, json={"norma": "JORC", "criterios": {
        "corte": {"estado": "cumpre", "comentario": "1 mm em toda a lavaria"}}})
    assert r.status_code == 200, r.text
    linha = next(c for s in r.json()["seccoes"] for c in s["criterios"] if c["codigo"] == "corte")
    assert linha["estado"] == "cumpre" and linha["confirmado"] and linha["avaliado_por"]
    # SAMREC tem a sua própria organização (F5-20) e guarda à parte
    s = cliente.get(f"/resources/{e['id']}/table1?norma=SAMREC", headers=admin_a).json()
    assert s["seccoes"][0]["titulo"].startswith("1. Esboço") and len(s["seccoes"]) == 7
    assert next(c for x in s["seccoes"] for c in x["criterios"] if c["codigo"] == "corte")["estado"] is None
    # F5-19: PDF e Word
    pdf = cliente.get(f"/resources/{e['id']}/table1/exportar?formato=pdf", headers=admin_a)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    docx = cliente.get(f"/resources/{e['id']}/table1/exportar?formato=docx&norma=SAMREC", headers=admin_a)
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    assert "Table1_SAMREC" in docx.headers["content-disposition"]
