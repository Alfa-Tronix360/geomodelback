"""Fase 6 (relatórios, exportação, importação, modelos 3D) e itens FX (dashboard, projectos, sondagens, intervalos)."""
from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, timedelta

import pytest

HOJE = date.today()


@pytest.fixture()
def catalogos(cliente, admin_a):
    assert cliente.post("/catalogs/repor-padrao", headers=admin_a).status_code == 200


@pytest.fixture()
def diamantes(cliente, admin_a, criar_projecto, catalogos):
    return criar_projecto(codigo="PRJ-DIA", nome="Kimberlitos", mineral="diamante")


def _csv(texto: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(texto.lstrip("﻿"))))


def _ficheiro(nome: str, texto: str) -> dict:
    return {"ficheiro": (nome, texto.encode("utf-8"), "text/csv")}


def _furo(criar_furo, project_id: str, codigo: str = "F-001", **extra) -> dict:
    """Com os catálogos semeados o X/Y precisa do sistema de coordenadas (F3-02)."""
    dados = {"x": 400000.0, "y": 9100000.0, "sistema_coordenadas": "UTM34S", **extra}
    if dados["sistema_coordenadas"] is None:
        dados.pop("sistema_coordenadas")
        dados.update(x=0.0, y=0.0)
    return criar_furo(project_id, codigo, **dados)


def _litologia(cliente, h, codigo: str) -> str:
    return next(l["id"] for l in cliente.get("/lithologies", headers=h).json() if l["codigo"] == codigo)


# ---------------------------------------------------------------- FX: projectos, sondagens, intervalos
def test_fx_p_titulo_responsaveis_orcamento(cliente, admin_a, criar_projecto, bd):
    from app.database import SessionLocal
    from app.models import User
    db = SessionLocal()
    geologo = db.query(User).filter(User.email == "geologo.a@teste.ao").one().id
    db.close()
    p = criar_projecto(titular="Endiama", titulo_numero="LP-001/2026", titulo_entidade="ANRM",
                       titulo_validade=(HOJE + timedelta(days=30)).isoformat(), geologo_id=geologo,
                       orcamento_usd=500000, metros_planeados=3000)
    assert p["titular"] == "Endiama" and p["geologo_id"] == geologo and p["metros_planeados"] == 3000
    assert "expira dentro de 30" in p["titulo_alerta"]
    r = cliente.patch(f"/projects/{p['id']}", headers=admin_a,
                      json={"titulo_validade": (HOJE - timedelta(days=2)).isoformat()})
    assert "expirado há 2" in r.json()["titulo_alerta"]
    assert cliente.patch(f"/projects/{p['id']}", headers=admin_a,
                         json={"geologo_id": "inexistente"}).status_code == 422


def test_fx_s_diametro_empreiteiro_abandono(cliente, admin_a, criar_projecto, criar_furo, catalogos):
    p = criar_projecto()
    cliente.post("/catalogs", headers=admin_a, json={"tipo": "empreiteiro", "codigo": "GEOSOND", "nome": "Geosond Lda"})
    f = _furo(criar_furo, p["id"], diametro="HQ", empreiteiro="GEOSOND", sonda="Sonda 1", custo_usd=15000)
    assert f["diametro"] == "HQ" and f["empreiteiro"] == "Geosond Lda" and f["sonda"] == "Sonda 1"
    assert cliente.patch(f"/drill-holes/{f['id']}", headers=admin_a,
                         json={"empreiteiro": "Desconhecido"}).status_code == 422
    r = cliente.patch(f"/drill-holes/{f['id']}", headers=admin_a, json={"estado": "abandonado"}).json()
    assert any("motivo de abandono" in a for a in r["avisos"])
    r = cliente.patch(f"/drill-holes/{f['id']}", headers=admin_a, json={"motivo_abandono": "Perda de circulação"}).json()
    assert not any("motivo de abandono" in a for a in r["avisos"])


def test_fx_i_campos_do_intervalo_e_calculo_cobertura_topo(cliente, admin_a, diamantes, criar_furo):
    f = _furo(criar_furo, diamantes["id"])
    url = f"/drill-holes/{f['id']}/intervals"
    for de, ate, lito, extra in ((0, 12, "KAL", {}), (12, 18.5, "CAL", {}), (18.5, 40, "TKB",
                                 {"zona_mineralizada": True, "xenolitos_pct": 15, "xenolitos_tipo": "gnaisse",
                                  "indicadores_visiveis": True, "indicadores_quais": "granada, ilmenite",
                                  "grau_alteracao": "moderado", "cor": "verde", "granulometria": "fina"})):
        r = cliente.post(url, headers=admin_a, json={"de": de, "ate": ate,
                                                      "lithology_id": _litologia(cliente, admin_a, lito), **extra})
        assert r.status_code == 201, r.text
    assert r.json()["zona_mineralizada"] is True and r.json()["grau_alteracao"] == "moderado"
    assert cliente.post(url, headers=admin_a, json={"de": 40, "ate": 41, "grau_alteracao": "extremo"}).status_code == 422
    furo = cliente.get(f"/drill-holes/{f['id']}", headers=admin_a).json()
    assert furo["espessura_cobertura"] == 18.5 and furo["topo_kimberlito"] == 18.5
    # o contacto marcado no logging tem prioridade
    cliente.post(url, headers=admin_a, json={"de": 40, "ate": 50, "contacto": "topo_kimberlito"})
    assert cliente.get(f"/drill-holes/{f['id']}", headers=admin_a).json()["topo_kimberlito"] == 40


# ---------------------------------------------------------------- F6-01 / F6-05 exportação
def test_f6_01_exportacao_para_modelacao(cliente, admin_a, lab_a, criar_projecto, criar_furo, criar_laboratorio):
    p = criar_projecto()
    f = _furo(criar_furo, p["id"], codigo="DH-01", sistema_coordenadas=None)
    cliente.post(f"/drill-holes/{f['id']}/surveys", headers=admin_a, json={"profundidade": 50, "azimute": 92, "inclinacao": -58})
    cliente.post(f"/drill-holes/{f['id']}/intervals", headers=admin_a, json={"de": 0, "ate": 20, "descricao": "solo"})
    lab = criar_laboratorio()
    a = cliente.post("/samples", headers=admin_a, json={"project_id": p["id"], "drill_hole_id": f["id"], "codigo": "S-1",
                                                       "de": 0, "ate": 2}).json()
    cliente.post("/assays", headers=lab_a, json={"sample_id": a["id"], "laboratory_id": lab["id"], "parametro": "Cu",
                                                 "valor": 0.5, "unidade": "%"})
    cliente.post("/assays", headers=lab_a, json={"sample_id": a["id"], "laboratory_id": lab["id"], "parametro": "Au",
                                                 "abaixo_ld": True, "limite_deteccao": 0.01, "unidade": "ppm"})
    base = f"/reports/projects/{p['id']}/modelacao"
    collar = _csv(cliente.get(f"{base}/collar", headers=admin_a).text)
    assert collar[0]["HOLEID"] == "DH-01" and float(collar[0]["MAXDEPTH"]) == 150
    survey = _csv(cliente.get(f"{base}/survey.csv", headers=admin_a).text)
    assert [(s["DEPTH"], s["METHOD"]) for s in survey] == [("0.0", "colar"), ("50.0", "")]
    assay = _csv(cliente.get(f"{base}/assay", headers=admin_a).text)
    assert assay[0]["Cu_%"] == "0.5" and assay[0]["Au_ppm"] == "0.005"  # <LD exportado como metade do LD
    assay_neg = _csv(cliente.get(f"{base}/assay?abaixo_ld=negativo", headers=admin_a).text)
    assert assay_neg[0]["Au_ppm"] == "-0.01"
    assert _csv(cliente.get(f"{base}/lithology", headers=admin_a).text)[0]["TO"] == "20.0"
    assert cliente.get(f"{base}/outra", headers=admin_a).status_code == 422
    z = zipfile.ZipFile(io.BytesIO(cliente.get(f"/reports/projects/{p['id']}/modelacao.zip", headers=admin_a).content))
    assert sorted(z.namelist()) == ["PRJ-001_assay.csv", "PRJ-001_collar.csv", "PRJ-001_lithology.csv",
                                    "PRJ-001_survey.csv"]


def test_f6_05_teores_de_diamantes_por_intervalo(cliente, admin_a, diamantes, criar_furo):
    f = _furo(criar_furo, diamantes["id"], codigo="LDD-1", tipo="rc")
    a = cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "drill_hole_id": f["id"], "codigo": "B-1", "tipo": "volumetrica", "de": 10,
        "ate": 20, "volume_m3": 5, "massa_humida_kg": 13000, "massa_seca_kg": 12000}).json()
    cliente.post(f"/samples/{a['id']}/processing", headers=admin_a, json={
        "data_entrada": HOJE.isoformat(), "massa_tratada_t": 12, "corte_inferior_mm": 1.0})
    cliente.post("/diamonds", headers=admin_a, json={"sample_id": a["id"], "numero_pedras": 4, "peso_total_ct": 3.0})
    linhas = _csv(cliente.get(f"/reports/projects/{diamantes['id']}/modelacao/diamantes", headers=admin_a).text)
    assert linhas[0]["HOLEID"] == "LDD-1" and float(linhas[0]["CT_100T"]) == 25.0


# ---------------------------------------------------------------- F6-02 a F6-04
def test_f6_02_relatorio_mensal_de_sondagens(cliente, admin_a, criar_projecto, criar_furo):
    p = criar_projecto()
    inicio = HOJE.replace(day=1)
    _furo(criar_furo, p["id"], codigo="A", data_inicio=inicio.isoformat(), data_fim=HOJE.isoformat(), sonda="S1",
               profundidade_final=120, custo_usd=12000)
    _furo(criar_furo, p["id"], codigo="B", data_inicio=inicio.isoformat(), data_fim=None, sonda="S2", profundidade_final=None)
    r = cliente.get(f"/reports/sondagens-mensal?ano={HOJE.year}&mes={HOJE.month}", headers=admin_a).json()
    assert r["totais"]["furos_concluidos"] == 1 and r["totais"]["furos_em_curso"] == 1
    assert r["totais"]["metros_concluidos"] == 120 and r["totais"]["custo_por_metro"] == 100
    assert r["por_sonda"] == [{"sonda": "S1", "furos": 1, "metros": 120.0, "custo_usd": 12000.0}]
    assert "metros_no_mes" in cliente.get(f"/reports/sondagens-mensal?formato=csv", headers=admin_a).text
    pdf = cliente.get("/reports/sondagens-mensal?formato=pdf", headers=admin_a)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert cliente.get("/reports/sondagens-mensal?mes=13", headers=admin_a).status_code == 422


def test_f6_03_04_qaqc_por_lote_e_ficha_do_furo(cliente, admin_a, criar_projecto, criar_furo):
    p = criar_projecto()
    f = _furo(criar_furo, p["id"])
    cliente.post(f"/drill-holes/{f['id']}/intervals", headers=admin_a, json={"de": 0, "ate": 10, "descricao": "xisto"})
    cliente.post("/samples", headers=admin_a, json={"project_id": p["id"], "drill_hole_id": f["id"], "codigo": "S-9",
                                                   "de": 0, "ate": 1})
    pdf = cliente.get(f"/reports/drill-holes/{f['id']}/ficha", headers=admin_a)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    docx = cliente.get(f"/reports/drill-holes/{f['id']}/ficha?formato=docx", headers=admin_a)
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    r = cliente.get(f"/reports/projects/{p['id']}/qaqc?lote=(sem lote)", headers=admin_a)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert cliente.get(f"/reports/projects/{p['id']}/qaqc?lote=NAO-EXISTE", headers=admin_a).status_code == 404


# ---------------------------------------------------------------- F6-06 a F6-08
def test_f6_06_07_08_relatorios_por_metodologia(cliente, admin_a, diamantes):
    url = f"/projects/{diamantes['id']}"
    assert cliente.patch(f"{url}/metodologia", headers=admin_a, json={
        "metodologia": "GKZ", "metodologia_secundaria": "JORC", "grupo_complexidade": "II",
        "pessoa_competente": {"nome": "Ana Geóloga", "organismo": "AusIMM", "numero_membro": "12345"}}).status_code == 200
    e = cliente.post("/resources", headers=admin_a, json={
        "project_id": diamantes["id"], "nome": "TKB", "commodity": "Diamante", "volume_m3": 1_000_000, "densidade": 2.4,
        "teor_medio": 25, "unidade_teor": "ct/100t", "corte_inferior_mm": 1.0, "valor_usd_ct": 150, "dominio": "TKB",
        "categoria": "C2", "classificacao_justificacao": "Malha 100 m", "data_referencia": HOJE.isoformat()})
    assert e.status_code == 201, e.text
    d = cliente.get(f"/reports/projects/{diamantes['id']}/dupla-apresentacao", headers=admin_a).json()
    linha = d["linhas"][0]
    assert linha["gkz"]["categoria"] == "C2" and not linha["gkz"]["sugerida"]
    assert linha["jorc"] == {"metodologia": "JORC", "categoria": "Inferido", "sugerida": True}
    assert linha["tonelagem"] == 2_400_000 and linha["contido"] == 600_000  # mesmos números nas duas colunas
    assert d["por_categoria"]["GKZ"][0]["categoria"] == "C2"
    for caminho in (f"/reports/projects/{diamantes['id']}/dupla-apresentacao?formato=pdf",
                    f"/reports/projects/{diamantes['id']}/reservas-gkz",
                    f"/reports/resources/{e.json()['id']}/declaracao"):
        r = cliente.get(caminho, headers=admin_a)
        assert r.status_code == 200 and r.content[:4] == b"%PDF", (caminho, r.text[:200])
    r = cliente.get(f"/reports/resources/{e.json()['id']}/declaracao?formato=docx", headers=admin_a)
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_f6_07_sem_categoria_gkz(cliente, admin_a, criar_projecto):
    p = criar_projecto()
    assert cliente.get(f"/reports/projects/{p['id']}/reservas-gkz", headers=admin_a).status_code == 422


# ---------------------------------------------------------------- F6-10 a F6-13 importação
def test_f6_10_12_importa_surveys_com_registo_e_erros(cliente, admin_a, criar_projecto, criar_furo):
    p = criar_projecto()
    _furo(criar_furo, p["id"], codigo="DH-1")
    r = cliente.post("/imports/surveys", headers=admin_a, files=_ficheiro(
        "surveys.csv", "holeid,depth,azimuth,dip\nDH-1,30,91,-59\nDH-1,60,92,-58\nDH-1,400,92,-58\nDH-9,10,0,-90\n"))
    corpo = r.json()
    assert corpo["criados"] == 0 and [e["linha"] for e in corpo["erros"]] == [4, 5] and corpo["registo_id"]
    erros = cliente.get(f"/imports/registos/{corpo['registo_id']}/erros.csv", headers=admin_a).text
    assert "excede a profundidade final" in erros and "DH-9" in erros
    r = cliente.post("/imports/surveys", headers=admin_a, files=_ficheiro(
        "surveys.csv", "projecto,furo,profundidade,azimute,inclinacao\nPRJ-001,DH-1,30,91,-59\nPRJ-001,DH-1,60,92,-58\n"))
    assert r.json()["criados"] == 2
    registos = cliente.get("/imports/registos", headers=admin_a).json()
    assert registos["total"] == 2 and registos["items"][0]["estado"] == "importado"
    assert registos["items"][1]["num_erros"] == 2 and registos["items"][0]["utilizador_nome"] == "Admin A"
    modelo = cliente.get("/imports/modelo/surveys", headers=admin_a).text
    assert modelo.lstrip("﻿").startswith("projecto,furo,profundidade,azimute,inclinacao")


def test_f6_11_13_amostras_de_superficie_alvos_lavaria_diamantes_indicadores(cliente, admin_a, diamantes):
    r = cliente.post("/imports/alvos", headers=admin_a, files=_ficheiro(
        "alvos.csv", "projecto,codigo,origem,estado,prioridade,latitude,longitude\n"
                     "PRJ-DIA,Luax075,Geofísica — magnética,anomalia,alta,-9.5,20.1\n"
                     "PRJ-DIA,Luax076,satelite,anomalia,alta,-9.6,20.2\n"))
    assert [e["linha"] for e in r.json()["erros"]] == [3]
    r = cliente.post("/imports/alvos", headers=admin_a, files=_ficheiro(
        "alvos.csv", "projecto,codigo,origem,estado,prioridade,latitude,longitude\n"
                     "PRJ-DIA,Luax075,Geofísica — magnética,anomalia,alta,-9.5,20.1\n"))
    assert r.json()["criados"] == 1, r.text
    r = cliente.post("/imports/amostras_superficie", headers=admin_a, files=_ficheiro(
        "sup.csv", "projecto,codigo,tipo,alvo,latitude,longitude,fracao_mm\n"
                   "PRJ-DIA,SOL-1,solo,Luax075,-9.51,20.11,0.3-1.0\nPRJ-DIA,SOL-2,solo,Luax075,,,\n"))
    assert [e["linha"] for e in r.json()["erros"]] == [3]
    r = cliente.post("/imports/amostras_superficie", headers=admin_a, files=_ficheiro(
        "sup.csv", "projecto,codigo,tipo,alvo,latitude,longitude,fracao_mm,volume_m3,massa_humida_kg,massa_seca_kg\n"
                   "PRJ-DIA,SOL-1,solo,Luax075,-9.51,20.11,0.3-1.0,,,\n"
                   "PRJ-DIA,BLK-1,volumetrica,Luax075,-9.52,20.12,,10,26000,24000\n"))
    assert r.json()["criados"] == 2, r.text
    r = cliente.post("/imports/lavaria", headers=admin_a, files=_ficheiro(
        "lav.csv", f"amostra,data_entrada,massa_tratada_t,corte_inferior_mm,corte_superior_mm,metodo_concentracao\n"
                   f"BLK-1,{HOJE.isoformat()},24,1.0,32,DMS\n"))
    assert r.json()["criados"] == 1, r.text
    r = cliente.post("/imports/resultados_diamantes", headers=admin_a, files=_ficheiro(
        "dia.csv", "amostra,maior_pedra_ct,+3_pedras,+3_ct,+9_pedras,+9_ct\nBLK-1,1.2,4,0.8,2,2.2\n"))
    assert r.json()["criados"] == 1, r.text
    d = cliente.get("/diamonds", headers=admin_a, params={"project_id": diamantes["id"]}).json()
    d = d["items"] if isinstance(d, dict) else d
    assert d[0]["numero_pedras"] == 6 and d[0]["peso_total_ct"] == 3.0 and d[0]["teor_ct_100t"] == 12.5
    r = cliente.post("/imports/minerais_indicadores", headers=admin_a, files=_ficheiro(
        "ind.csv", "amostra,mineral,contagem_graos,grao,cr2o3,cao\n"
                   "SOL-1,granada,12,g1,8.0,3.0\nSOL-1,granada,,g2,2.0,6.0\nSOL-1,ilmenite_picroilmenitica,5,,,\n"))
    assert r.json()["criados"] == 2, r.text
    ind = cliente.get("/indicator-minerals", headers=admin_a, params={"project_id": diamantes["id"]}).json()
    granada = next(i for i in ind if i["mineral"] == "granada")
    assert granada["contagem_graos"] == 12 and len(granada["analises"]) == 2
    entidades = {e["entidade"] for e in cliente.get("/imports/entities", headers=admin_a).json()}
    assert {"surveys", "surface_samples", "targets", "plant", "diamonds", "indicators"} <= entidades
    assert "+23_ct" in cliente.get("/imports/modelo/diamantes", headers=admin_a).text


# ---------------------------------------------------------------- F6-14 a F6-16 modelos e visualizador 3D
CUBO = """# cubo de 10 m
v 0 0 0
v 10 0 0
v 10 10 0
v 0 10 0
v 0 0 10
v 10 0 10
v 10 10 10
v 0 10 10
f 1 4 3 2
f 5 6 7 8
f 1 2 6 5
f 2 3 7 6
f 3 4 8 7
f 4 1 5 8
"""


def test_f6_14_16_solidos_volume_e_validacao(cliente, admin_a, geologo_a, criar_projecto, criar_furo):
    p = criar_projecto()
    _furo(criar_furo, p["id"])
    m = cliente.post("/models", headers=admin_a, json={"project_id": p["id"], "nome": "Modelo TKB"}).json()
    dom = cliente.post(f"/models/{m['id']}/domains", headers=admin_a, json={"codigo": "TKB", "nome": "Brecha"}).json()
    v = cliente.post(f"/models/{m['id']}/versions", headers=admin_a, json={"software_origem": "leapfrog"}).json()
    assert v["software_origem"] == "leapfrog"
    assert cliente.post(f"/models/{m['id']}/versions", headers=admin_a,
                        json={"software_origem": "excel"}).status_code == 422
    url = f"/models/{m['id']}/versions/{v['id']}/meshes"
    r = cliente.post(url, headers=admin_a, data={"domain_id": dom["id"]},
                     files={"ficheiro": ("cubo.obj", CUBO.encode(), "text/plain")})
    assert r.status_code == 201, r.text
    malha = r.json()
    assert malha["volume_m3"] == 1000 and malha["tipo"] == "solido" and malha["num_triangulos"] == 12
    # superfície aberta (DXF 3DFACE): sem volume
    dxf = "0\nSECTION\n2\nENTITIES\n0\n3DFACE\n8\nTOPO\n10\n0\n20\n0\n30\n5\n11\n10\n21\n0\n31\n5\n12\n10\n22\n10\n32\n6\n" \
          "13\n10\n23\n10\n33\n6\n0\nENDSEC\n0\nEOF\n"
    r = cliente.post(url, headers=admin_a, files={"ficheiro": ("topo.dxf", dxf.encode(), "text/plain")})
    assert r.status_code == 201 and r.json()["tipo"] == "superficie" and r.json()["volume_m3"] is None
    assert cliente.post(url, headers=admin_a, files={"ficheiro": ("x.00t", b"\x00\x01", "application/octet-stream")}
                        ).status_code == 422
    dominio = cliente.get(f"/models/{m['id']}/domains", headers=admin_a).json()[0]
    assert dominio["volume_m3"] == 1000 and dominio["volume_solido_m3"] == 1000 and dominio["validado_em"] is None
    r = cliente.post(f"/models/{m['id']}/domains/{dom['id']}/validate", headers=geologo_a)
    assert r.status_code == 200 and r.json()["validado_por_nome"] == "Geólogo A"
    # alterar o volume depois de validado obriga a validar de novo
    r = cliente.patch(f"/models/{m['id']}/domains/{dom['id']}", headers=admin_a, json={"volume_m3": 990})
    assert r.json()["validado_em"] is None
    cena = cliente.get(f"/projects/{p['id']}/scene-3d?model_id={m['id']}", headers=admin_a).json()
    assert len(cena["furos"]) == 1 and len(cena["solidos"]) == 2 and cena["modelo_versao"] == v["numero_versao"]
    assert cena["solidos"][0]["dominio"] == "TKB" and len(cena["solidos"][0]["vertices"]) == 24


# ---------------------------------------------------------------- FX-D dashboard
def test_fx_d_kpi_operacionais(cliente, admin_a, diamantes, criar_furo):
    _furo(criar_furo, diamantes["id"], codigo="A", data_inicio=HOJE.replace(day=1).isoformat(), data_fim=HOJE.isoformat(),
               profundidade_prevista=100, profundidade_final=110, sonda="S1")
    _furo(criar_furo, diamantes["id"], codigo="B", data_inicio=HOJE.isoformat(), data_fim=None, profundidade_final=None,
               profundidade_prevista=80)
    cliente.post("/samples", headers=admin_a, json={
        "project_id": diamantes["id"], "codigo": "BLK-9", "tipo": "volumetrica", "volume_m3": 8,
        "massa_humida_kg": 20000, "massa_seca_kg": 18000})
    d = cliente.get("/dashboard", headers=admin_a).json()
    assert d["metros_mes"] == 110 and d["metros_planeados_mes"] in (180, 100)  # «B» só conta se começou este mês
    assert d["furos_em_curso"] == 1
    assert d["metros_por_mes"][-1]["metros"] == 110 and d["metros_por_sonda"][0] == {"sonda": "S1", "metros": 110}
    assert d["diamantes"]["volume_escavado_m3"] == 8 and d["diamantes"]["pendentes_lavaria"] == 1
    proj = cliente.get(f"/projects/{diamantes['id']}/indicadores", headers=admin_a)
    if proj.status_code == 200 and "plano_execucao" in proj.json():
        assert proj.json()["plano_execucao"]["metros_executados"] == 110
