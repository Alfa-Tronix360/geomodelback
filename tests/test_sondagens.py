"""Validação de sondagens, surveys, intervalos e trajectória 3D."""
from __future__ import annotations


def test_sondagem_surveys_intervalos_e_trajectoria(cliente, criar_projecto, criar_furo, admin_a):
    projeto = criar_projecto()
    furo = criar_furo(projeto["id"], "F-001")
    base = f"/drill-holes/{furo['id']}"

    resposta = cliente.post(
        f"{base}/surveys",
        json={"profundidade": 0, "azimute": 90, "inclinacao": -60},
        headers=admin_a,
    )
    assert resposta.status_code == 201, resposta.text

    resposta = cliente.post(
        f"{base}/surveys",
        json={"profundidade": 0, "azimute": 90, "inclinacao": -60},
        headers=admin_a,
    )
    assert resposta.status_code == 409

    resposta = cliente.post(
        f"{base}/surveys",
        json={"profundidade": 200, "azimute": 90, "inclinacao": -60},
        headers=admin_a,
    )
    assert resposta.status_code == 422

    resposta = cliente.post(
        f"{base}/surveys",
        json={"profundidade": 50, "azimute": 91, "inclinacao": -61},
        headers=admin_a,
    )
    assert resposta.status_code == 201

    resposta = cliente.get(f"{base}/trajectory", headers=admin_a)
    assert resposta.status_code == 200, resposta.text
    trajectoria = resposta.json()
    # F1-08: extrapolada do último survey (50 m) até à profundidade final (150 m)
    assert trajectoria["comprimento"] == 150.0
    assert len(trajectoria["pontos"]) == 4
    assert trajectoria["pontos"][-2]["profundidade"] == 50.0
    assert trajectoria["pontos"][-1]["profundidade"] == 150.0

    resposta = cliente.post(
        f"{base}/intervals", json={"de": 0, "ate": 20}, headers=admin_a,
    )
    assert resposta.status_code == 201, resposta.text

    resposta = cliente.post(
        f"{base}/intervals", json={"de": 15, "ate": 30}, headers=admin_a,
    )
    assert resposta.status_code == 409

    resposta = cliente.post(
        f"{base}/intervals", json={"de": 20, "ate": 40}, headers=admin_a,
    )
    assert resposta.status_code == 201

    resposta = cliente.post(
        f"{base}/intervals", json={"de": 140, "ate": 160}, headers=admin_a,
    )
    assert resposta.status_code == 422

    resposta = cliente.patch(f"{base}", json={"profundidade_final": 30}, headers=admin_a)
    assert resposta.status_code == 422

    resposta = cliente.patch(f"{base}", json={"profundidade_final": 180}, headers=admin_a)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["profundidade_final"] == 180.0

    # F1-07: furo aprofundado além do previsto é aviso, não bloqueio
    resposta = cliente.patch(
        f"{base}", json={"profundidade_prevista": 100, "profundidade_final": 150},
        headers=admin_a,
    )
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["avisos"] and "excede a prevista" in resposta.json()["avisos"][0]


def test_furo_com_coordenadas_geograficas_invalidas(cliente, criar_projecto, admin_a):
    projeto = criar_projecto()
    resposta = cliente.post(
        "/drill-holes",
        json={"project_id": projeto["id"], "codigo": "F-LAT", "latitude": 100, "longitude": 20},
        headers=admin_a,
    )
    assert resposta.status_code == 422


def test_furo_exige_dados_minimos(cliente, criar_projecto, admin_a):
    """Um furo não se cria só com o projecto: faltam posição, cota, orientação e profundidade prevista."""
    projeto = criar_projecto()
    resposta = cliente.post("/drill-holes", json={"project_id": projeto["id"]}, headers=admin_a)
    assert resposta.status_code == 422
    mensagem = resposta.json()["detail"][0]["mensagem"]
    assert mensagem.startswith("Faltam dados obrigatórios do furo")
    for campo in ("coordenadas do colar", "cota Z", "azimute", "inclinação", "profundidade prevista"):
        assert campo in mensagem
    assert cliente.get(f"/drill-holes?project_id={projeto['id']}", headers=admin_a).json()["total"] == 0


def test_codigo_repetido_nao_duplica_furo(cliente, criar_projecto, criar_furo, admin_a):
    """O formulário envia o código sugerido: um segundo envio igual é recusado em vez de criar outro furo."""
    projeto = criar_projecto()
    criar_furo(projeto["id"], "FUR-001")
    dados = {"project_id": projeto["id"], "codigo": "FUR-001", "x": 0, "y": 0, "z": 100, "azimute": 0,
             "inclinacao": -90, "profundidade_prevista": 100}
    assert cliente.post("/drill-holes", json=dados, headers=admin_a).status_code == 409
    assert cliente.get(f"/drill-holes?project_id={projeto['id']}", headers=admin_a).json()["total"] == 1
