"""Fase 1 do guia de implementação (F1-01 a F1-12): cálculos, estados e KPI."""
from __future__ import annotations

from datetime import date, timedelta


def _estimativa(cliente, cabecalhos, project_id, **extra):
    dados = {"project_id": project_id, "nome": "Estimativa F1", "commodity": "Cu",
             "volume_m3": 1000, "densidade": 2.5, "teor_corte": 0.3, "teor_medio": 1.2,
             "unidade_teor": "%"}
    dados.update(extra)
    return cliente.post("/resources", json=dados, headers=cabecalhos)


# ---------------------------------------------------------------- F1-01 a F1-03
def test_f1_01_metal_usa_teor_medio_e_nao_teor_de_corte(cliente, criar_projecto, admin_a):
    projeto = criar_projecto()
    resposta = _estimativa(cliente, admin_a, projeto["id"])
    assert resposta.status_code == 201, resposta.text
    estimativa = resposta.json()
    assert estimativa["tonelagem"] == 2500.0
    assert estimativa["metal_contido"] == 30.0  # 2500 t × 1,2 % (não × 0,3 % do corte)

    # mudar o teor de corte não altera o metal
    resposta = cliente.patch(f"/resources/{estimativa['id']}", json={"teor_corte": 0.8}, headers=admin_a)
    assert resposta.json()["metal_contido"] == 30.0
    resposta = cliente.patch(f"/resources/{estimativa['id']}", json={"teor_medio": 2.0}, headers=admin_a)
    assert resposta.json()["metal_contido"] == 50.0

    # sem teor médio não há metal contido
    resposta = _estimativa(cliente, admin_a, projeto["id"], nome="Sem teor médio", teor_medio=None)
    assert resposta.json()["metal_contido"] is None


def test_f1_02_densidade_impossivel_recusada_e_invulgar_avisada(cliente, criar_projecto, admin_a):
    projeto = criar_projecto()
    # 3 m³ → 99 t implica 33 t/m³
    resposta = _estimativa(cliente, admin_a, projeto["id"], volume_m3=3, densidade=33)
    assert resposta.status_code == 422
    assert "Densidade impossível" in resposta.text

    resposta = _estimativa(cliente, admin_a, projeto["id"], densidade=5.6)
    assert resposta.status_code == 201
    assert resposta.json()["avisos"] and "invulgar" in resposta.json()["avisos"][0]

    resposta = _estimativa(cliente, admin_a, projeto["id"], nome="Normal", densidade=2.7)
    assert resposta.json()["avisos"] == []
    resposta = cliente.patch(f"/resources/{resposta.json()['id']}", json={"densidade": 40}, headers=admin_a)
    assert resposta.status_code == 422


def test_f1_03_metal_contido_tem_unidade(cliente, criar_projecto, admin_a):
    projeto = criar_projecto()
    casos = [("%", "t"), ("g/t", "t"), ("ppm", "t"), ("oz/t", "oz"), ("ct/100t", "ct")]
    for unidade, esperada in casos:
        resposta = _estimativa(cliente, admin_a, projeto["id"], nome=f"Unid {unidade}", unidade_teor=unidade)
        assert resposta.status_code == 201, resposta.text
        assert resposta.json()["unidade_metal"] == esperada

    # ct/100 t: 2500 t × 25 ct/100 t = 625 ct
    resposta = _estimativa(cliente, admin_a, projeto["id"], nome="Diamante", commodity="Diamante",
                           teor_medio=25, unidade_teor="ct/100t")
    assert resposta.json()["metal_contido"] == 625.0

    resposta = _estimativa(cliente, admin_a, projeto["id"], nome="Unidade errada", unidade_teor="xyz")
    assert resposta.status_code == 422


# ---------------------------------------------------------------- F1-04 e F1-05
def test_f1_04_kpi_iguais_em_dashboard_projecto_e_recursos(
        cliente, criar_projecto, criar_furo, criar_laboratorio, admin_a, lab_a):
    projeto = criar_projecto()
    furo = criar_furo(projeto["id"])
    laboratorio = criar_laboratorio()
    amostra = cliente.post("/samples", json={"project_id": projeto["id"], "drill_hole_id": furo["id"],
                                             "codigo": "AM-KPI", "de": 1, "ate": 2}, headers=admin_a).json()
    resultado = cliente.post("/assays", json={"sample_id": amostra["id"], "laboratory_id": laboratorio["id"],
                                              "parametro": "Cu", "valor": 1.1, "unidade": "%"},
                             headers=lab_a).json()
    cliente.post(f"/assays/{resultado['id']}/validate", headers=lab_a)
    # estimativa em rascunho (antes o Dashboard mostrava 0 t e Recursos 2500 t)
    assert _estimativa(cliente, admin_a, projeto["id"]).status_code == 201

    dashboard = cliente.get("/dashboard", headers=admin_a).json()
    do_projecto = cliente.get(f"/projects/{projeto['id']}/indicadores", headers=admin_a).json()
    de_recursos = cliente.get(f"/resources/resumo?project_id={projeto['id']}", headers=admin_a).json()
    for dados in (dashboard, do_projecto, de_recursos):
        assert dados["tonelagem_total"] == 2500.0
        assert dados["tonelagem_validada"] == 0.0
        assert dados["amostras"] == 1
        assert dados["amostras_analisadas"] == 1
        assert dados["resultados_validados"] == 1
        assert dados["metal_por_commodity"] == [
            {"commodity": "Cu", "unidade": "t", "valor": 30.0, "validado": 0.0}]


def test_f1_05_estado_da_amostra_acompanha_resultado(
        cliente, criar_projecto, criar_laboratorio, admin_a, lab_a):
    projeto = criar_projecto()
    laboratorio = criar_laboratorio()
    amostra = cliente.post("/samples", json={"project_id": projeto["id"], "codigo": "AM-EST"},
                           headers=admin_a).json()
    assert amostra["estado"] == "registada"

    resultado = cliente.post("/assays", json={"sample_id": amostra["id"], "laboratory_id": laboratorio["id"],
                                              "parametro": "Au", "valor": 0.4, "unidade": "g/t"},
                             headers=lab_a).json()
    assert cliente.get(f"/samples/{amostra['id']}", headers=admin_a).json()["estado"] == "analisada"

    # voltar à mão para "registada" com resultados não é possível
    resposta = cliente.patch(f"/samples/{amostra['id']}", json={"estado": "registada"}, headers=admin_a)
    assert resposta.json()["estado"] == "analisada"

    # sem resultados volta a "recebida"
    assert cliente.delete(f"/assays/{resultado['id']}", headers=admin_a).status_code == 204
    assert cliente.get(f"/samples/{amostra['id']}", headers=admin_a).json()["estado"] == "recebida"


# ---------------------------------------------------------------- F1-06
def test_f1_06_sem_estados_contraditorios_com_datas(cliente, criar_projecto, criar_furo, admin_a):
    futuro = (date.today() + timedelta(days=30)).isoformat()
    projeto = criar_projecto(estado="planeado", data_inicio=futuro)
    criar_furo(projeto["id"])  # furo concluído no passado
    assert cliente.get(f"/projects/{projeto['id']}", headers=admin_a).json()["estado"] == "planeado"

    # furo concluído com data de fim futura é recusado
    resposta = cliente.post("/drill-holes", json={"project_id": projeto["id"], "codigo": "F-FUT", "x": 0, "y": 0, "z": 100, "azimute": 0, "inclinacao": -90, "profundidade_prevista": 100,
                                                  "data_inicio": "2026-01-01", "data_fim": futuro},
                            headers=admin_a)
    assert resposta.status_code == 422
    furo = criar_furo(projeto["id"], "F-002", data_fim=None)
    resposta = cliente.patch(f"/drill-holes/{furo['id']}", json={"data_fim": futuro}, headers=admin_a)
    assert resposta.status_code == 422


# ---------------------------------------------------------------- F1-07 e F1-08
def test_f1_07_profundidade_final_acima_da_prevista_e_aviso(cliente, criar_projecto, criar_furo):
    projeto = criar_projecto()
    furo = criar_furo(projeto["id"], profundidade_prevista=200, profundidade_final=222)
    assert furo["profundidade_final"] == 222
    assert "22 m" in furo["avisos"][0]


def test_f1_08_comprimento_3d_igual_a_profundidade_final(cliente, criar_projecto, criar_furo, admin_a):
    projeto = criar_projecto()
    furo = criar_furo(projeto["id"], profundidade_prevista=250, profundidade_final=222)
    cliente.post(f"/drill-holes/{furo['id']}/surveys",
                 json={"profundidade": 200, "azimute": 90, "inclinacao": -60}, headers=admin_a)
    trajectoria = cliente.get(f"/drill-holes/{furo['id']}/trajectory", headers=admin_a).json()
    assert trajectoria["comprimento"] == 222.0
    assert trajectoria["pontos"][-1]["profundidade"] == 222.0

    # sem surveys usa a orientação do collar
    furo2 = criar_furo(projeto["id"], "F-002", profundidade_final=100)
    trajectoria = cliente.get(f"/drill-holes/{furo2['id']}/trajectory", headers=admin_a).json()
    assert trajectoria["comprimento"] == 100.0
    assert round(trajectoria["pontos"][-1]["z"], 2) == round(100 - 100 * 0.8660254, 2)


# ---------------------------------------------------------------- F1-11 e F1-12
def test_f1_11_auditoria_com_nome_codigo_e_ip(cliente, criar_projecto, criar_furo, admin_a):
    projeto = criar_projecto()
    criar_furo(projeto["id"], "FUR-001")
    resposta = cliente.get("/audit?entidade=drill_hole", headers={**admin_a, "X-Forwarded-For": "41.63.1.2"})
    registo = resposta.json()["items"][0]
    assert registo["user_nome"] == "Admin A"
    assert registo["entidade_codigo"] == "FUR-001"

    cliente.patch(f"/projects/{projeto['id']}", json={"nome": "Novo nome"},
                  headers={**admin_a, "X-Forwarded-For": "41.63.1.2, 10.0.0.1"})
    registo = cliente.get("/audit?entidade=project&accao=actualizar", headers=admin_a).json()["items"][0]
    assert registo["ip"] == "41.63.1.2"
    assert registo["entidade_codigo"] == "PRJ-001"


def test_f1_12_perfis_contam_membros(cliente, admin_a):
    perfis = {p["codigo"]: p for p in cliente.get("/roles", headers=admin_a).json()}
    assert perfis["company_admin"]["membros"] == 1
    assert perfis["geologist"]["membros"] == 1
