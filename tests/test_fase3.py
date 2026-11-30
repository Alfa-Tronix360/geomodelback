"""Fase 3 do guia: sistema de coordenadas, geometria do projecto e alvos (F3-01 a F3-06)."""
from __future__ import annotations

import io
import json
import zipfile

import pytest

from app.services.coordenadas import geo_para_utm


@pytest.fixture()
def catalogos(cliente, admin_a):
    assert cliente.post("/catalogs/repor-padrao", headers=admin_a).status_code == 200


# quadrado de ~10 km x 10 km em UTM 34S (Lunda Norte)
X0, Y0 = 400000.0, 9100000.0
QUADRADO_UTM = [[X0, Y0], [X0 + 10000, Y0], [X0 + 10000, Y0 + 10000], [X0, Y0 + 10000], [X0, Y0]]


def _shapefile_zip() -> bytes:
    import shapefile
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    escritor = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON)
    escritor.field("nome", "C")
    escritor.poly([QUADRADO_UTM])
    escritor.record("Concessão")
    escritor.close()
    prj = ('PROJCS["WGS_1984_UTM_Zone_34S",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
           'SPHEROID["WGS_1984",6378137.0,298.257223563]]],PROJECTION["Transverse_Mercator"]]')
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("concessao.shp", shp.getvalue())
        z.writestr("concessao.shx", shx.getvalue())
        z.writestr("concessao.dbf", dbf.getvalue())
        z.writestr("concessao.prj", prj)
    return saida.getvalue()


# ---------------------------------------------------------------- F3-01
def test_f3_01_importa_shapefile_utm_e_grava_no_projecto(cliente, criar_projecto, admin_a, catalogos):
    resposta = cliente.post("/geometria/importar", headers=admin_a,
                            files={"ficheiro": ("concessao.zip", _shapefile_zip(), "application/zip")})
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert dados["sistema_coordenadas"] == "UTM34S"  # lido do .prj
    assert abs(dados["area_km2"] - 100) < 0.5
    lon, lat = dados["geometria"]["coordinates"][0][0]
    assert -10 < lat < -7 and 19 < lon < 22  # convertido para WGS84

    projeto = criar_projecto()
    resposta = cliente.patch(f"/projects/{projeto['id']}", headers=admin_a, json={
        "geometria": dados["geometria"], "sistema_coordenadas": dados["sistema_coordenadas"],
        "area_km2": dados["area_km2"]})
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["sistema_coordenadas"] == "UTM34S"


def test_f3_01_kml_e_geojson(cliente, admin_a, catalogos):
    kml = ("<kml xmlns='http://www.opengis.net/kml/2.2'><Placemark><Polygon><outerBoundaryIs><LinearRing>"
           "<coordinates>20.0,-8.0,0 20.1,-8.0,0 20.1,-8.1,0 20.0,-8.1,0 20.0,-8.0,0</coordinates>"
           "</LinearRing></outerBoundaryIs></Polygon></Placemark></kml>")
    resposta = cliente.post("/geometria/importar", headers=admin_a,
                            files={"ficheiro": ("alvo.kml", kml.encode(), "application/xml")})
    assert resposta.status_code == 200, resposta.text
    assert 120 < resposta.json()["area_km2"] < 125  # ~0,1° x 0,1° perto de -8°

    # GeoJSON em UTM sem sistema: pede o sistema
    geojson = json.dumps({"type": "Polygon", "coordinates": [QUADRADO_UTM]}).encode()
    resposta = cliente.post("/geometria/importar", headers=admin_a,
                            files={"ficheiro": ("a.geojson", geojson, "application/json")})
    assert resposta.status_code == 422 and "sistema de coordenadas" in resposta.text
    resposta = cliente.post("/geometria/importar", headers=admin_a, data={"sistema_coordenadas": "UTM34S"},
                            files={"ficheiro": ("a.geojson", geojson, "application/json")})
    assert resposta.status_code == 200
    assert abs(resposta.json()["area_km2"] - 100) < 0.5


# ---------------------------------------------------------------- F3-02
def test_f3_02_sistema_de_coordenadas_e_levantamento_do_colar(cliente, criar_projecto, admin_a, catalogos):
    projeto = criar_projecto()
    base = {"project_id": projeto["id"], "z": 900, "azimute": 0, "inclinacao": -90, "profundidade_prevista": 100}
    # X/Y sem sistema: recusado
    resposta = cliente.post("/drill-holes", headers=admin_a, json={**base, "codigo": "F1", "x": X0, "y": Y0})
    assert resposta.status_code == 422 and "sistema de coordenadas" in resposta.text
    # X/Y em UTM 34S: latitude/longitude calculadas
    resposta = cliente.post("/drill-holes", headers=admin_a, json={
        **base, "codigo": "F1", "x": X0, "y": Y0, "sistema_coordenadas": "UTM34S", "metodo_levantamento": "dgps"})
    assert resposta.status_code == 201, resposta.text
    furo = resposta.json()
    assert furo["metodo_levantamento"] == "DGPS"
    x, y, zona, _ = geo_para_utm(furo["latitude"], furo["longitude"], zona=34)
    assert abs(x - X0) < 0.5 and abs(y - Y0) < 0.5
    # só latitude/longitude: sistema escolhido pelo fuso
    resposta = cliente.post("/drill-holes", headers=admin_a, json={
        **base, "codigo": "F2", "latitude": -8.5, "longitude": 13.2, "metodo_levantamento": "GPS"})
    assert resposta.json()["sistema_coordenadas"] == "UTM33S"
    # X/Y e latitude/longitude contraditórios
    resposta = cliente.post("/drill-holes", headers=admin_a, json={
        **base, "codigo": "F3", "x": X0, "y": Y0, "latitude": -8.5, "longitude": 13.2,
        "sistema_coordenadas": "UTM34S"})
    assert resposta.status_code == 422 and "não coincidem" in resposta.text
    # método inválido
    resposta = cliente.post("/drill-holes", headers=admin_a, json={**base, "codigo": "F4", "latitude": -8.5, "longitude": 13.2, "metodo_levantamento": "GPS de mão"})
    assert resposta.status_code == 422


# ---------------------------------------------------------------- F3-03 a F3-06
def _alvo(cliente, cabecalhos, project_id, codigo="Luax075", **extra):
    dados = {"project_id": project_id, "codigo": codigo, "origem": "geofisica_magnetica",
             "latitude": -8.0, "longitude": 20.5, "prioridade": "alta"}
    dados.update(extra)
    return cliente.post("/targets", json=dados, headers=cabecalhos)


def test_f3_03_alvo_com_campos_do_documento(cliente, criar_projecto, admin_a, geologo_a, catalogos):
    projeto = criar_projecto()
    contorno = {"type": "Polygon", "coordinates": [[[20.49, -7.99], [20.51, -7.99], [20.51, -8.01],
                                                    [20.49, -8.01], [20.49, -7.99]]]}
    resposta = _alvo(cliente, geologo_a, projeto["id"], contorno=contorno)
    assert resposta.status_code == 201, resposta.text
    alvo = resposta.json()
    assert alvo["estado"] == "anomalia"
    assert alvo["sistema_coordenadas"] == "UTM34S"
    assert alvo["centro_x"] is not None
    assert 480 < alvo["area_ha"] < 500  # ~2,2 km x 2,2 km
    assert _alvo(cliente, admin_a, projeto["id"]).status_code == 409  # código único
    assert _alvo(cliente, admin_a, projeto["id"], codigo="X1", origem="radar").status_code == 422
    resposta = cliente.patch(f"/targets/{alvo['id']}", json={"estado": "kimberlito_confirmado"}, headers=geologo_a)
    assert resposta.json()["estado"] == "kimberlito_confirmado"


def test_f3_04_05_furo_e_amostras_ligados_ao_alvo(cliente, criar_projecto, criar_furo, admin_a, catalogos):
    projeto = criar_projecto()
    outro = criar_projecto(codigo="PRJ-002", nome="Outro")
    alvo = _alvo(cliente, admin_a, projeto["id"]).json()
    alvo_outro = _alvo(cliente, admin_a, outro["id"], codigo="Luax100").json()

    # alvo de outro projecto: recusado
    resposta = cliente.post("/drill-holes", headers=admin_a, json={
        "project_id": projeto["id"], "codigo": "FX", "target_id": alvo_outro["id"], "x": X0, "y": Y0,
        "sistema_coordenadas": "UTM34S", "z": 900, "azimute": 0, "inclinacao": -90, "profundidade_prevista": 100})
    assert resposta.status_code == 422

    furo = criar_furo(projeto["id"], sistema_coordenadas="UTM34S", x=X0, y=Y0, target_id=alvo["id"])
    assert furo["target_id"] == alvo["id"] and furo["alvo_codigo"] == "Luax075"
    # furo concluído → alvo passa de anomalia a testada
    assert cliente.get(f"/targets/{alvo['id']}", headers=admin_a).json()["estado"] == "testada"

    # amostra do furo herda o alvo; amostra de superfície escolhe o alvo
    amostra_furo = cliente.post("/samples", headers=admin_a, json={
        "project_id": projeto["id"], "drill_hole_id": furo["id"], "codigo": "AM-F", "de": 1, "ate": 2}).json()
    assert amostra_furo["target_id"] == alvo["id"]
    amostra_sup = cliente.post("/samples", headers=admin_a, json={
        "project_id": projeto["id"], "codigo": "AM-S", "tipo": "solo", "target_id": alvo["id"],
        "latitude": -8.0, "longitude": 20.5}).json()  # F4-03: superfície precisa de coordenadas
    assert amostra_sup["target_id"] == alvo["id"]
    alvo = cliente.get(f"/targets/{alvo['id']}", headers=admin_a).json()
    assert alvo["num_furos"] == 1 and alvo["num_amostras"] == 2
    # não se apaga um alvo com furos
    assert cliente.delete(f"/targets/{alvo['id']}", headers=admin_a).status_code == 409


def test_f3_06_funil_no_dashboard(cliente, criar_projecto, admin_a, catalogos):
    projeto = criar_projecto()
    for codigo, estado in (("A1", "anomalia"), ("A2", "testada"), ("A3", "kimberlito_confirmado"),
                           ("A4", "mineralizado"), ("A5", "esteril"), ("A6", "descartado")):
        assert _alvo(cliente, admin_a, projeto["id"], codigo=codigo, estado=estado).status_code == 201
    funil = cliente.get("/dashboard", headers=admin_a).json()["funil_alvos"]
    assert funil == {"anomalias": 6, "testadas": 4, "kimberlitos": 3, "mineralizados": 1, "descartados": 1}
    assert cliente.get(f"/projects/{projeto['id']}/indicadores", headers=admin_a).json()["funil_alvos"] == funil


def test_f3_permissoes_de_alvos(cliente, admin_a, lab_a, criar_projecto, catalogos):
    projeto = criar_projecto()
    assert _alvo(cliente, lab_a, projeto["id"]).status_code == 403  # técnico de laboratório só consulta
    assert cliente.get("/targets", headers=lab_a).status_code == 200
