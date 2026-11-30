"""Importação de geometrias (SHP, KML/KMZ, GeoJSON) — Fase 3 (F3-01).

Todas as geometrias ficam guardadas em GeoJSON WGS84 (longitude, latitude), que é o que o mapa
usa. O sistema de coordenadas de origem fica registado à parte (código do catálogo). Quando o
ficheiro vem em UTM, as coordenadas são convertidas com o sistema indicado (ou o do .prj).
"""
from __future__ import annotations

import io
import json
import math
import re
import zipfile
from typing import Any
from xml.etree import ElementTree

from app.services.coordenadas import geo_para_utm, utm_para_geo, zona_de_epsg

TIPOS_AREA = ("Polygon", "MultiPolygon")


class ErroGeometria(ValueError):
    pass


# ---------------------------------------------------------------- leitores
def _geojson(conteudo: bytes) -> tuple[dict, int | None]:
    try:
        dados = json.loads(conteudo.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErroGeometria("O ficheiro GeoJSON não é JSON válido")
    epsg = None
    nome_crs = str(((dados.get("crs") or {}).get("properties") or {}).get("name", ""))
    achado = re.search(r"EPSG::?(\d+)", nome_crs)
    if achado:
        epsg = int(achado.group(1))
    if dados.get("type") == "FeatureCollection":
        geometrias = [f.get("geometry") for f in dados.get("features") or [] if f.get("geometry")]
    elif dados.get("type") == "Feature":
        geometrias = [dados.get("geometry")]
    else:
        geometrias = [dados]
    return _juntar([g for g in geometrias if g]), epsg


def _kml_texto(conteudo: bytes) -> dict:
    try:
        raiz = ElementTree.fromstring(conteudo)
    except ElementTree.ParseError:
        raise ErroGeometria("O ficheiro KML não é XML válido")
    poligonos = []
    for elemento in raiz.iter():
        if elemento.tag.split("}")[-1] != "Polygon":
            continue
        aneis = []
        for filho in elemento.iter():
            etiqueta = filho.tag.split("}")[-1]
            if etiqueta in ("outerBoundaryIs", "innerBoundaryIs"):
                for coords in filho.iter():
                    if coords.tag.split("}")[-1] == "coordinates" and coords.text:
                        anel = []
                        for trio in coords.text.split():
                            partes = trio.split(",")
                            anel.append([float(partes[0]), float(partes[1])])
                        # o exterior vem primeiro
                        if etiqueta == "outerBoundaryIs":
                            aneis.insert(0, anel)
                        else:
                            aneis.append(anel)
        if aneis:
            poligonos.append({"type": "Polygon", "coordinates": aneis})
    if not poligonos:
        raise ErroGeometria("O KML não tem nenhum polígono")
    return _juntar(poligonos)


def _kml(conteudo: bytes, kmz: bool) -> tuple[dict, int | None]:
    if kmz:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo:
            nomes = [n for n in arquivo.namelist() if n.lower().endswith(".kml")]
            if not nomes:
                raise ErroGeometria("O KMZ não contém nenhum ficheiro .kml")
            conteudo = arquivo.read(nomes[0])
    return _kml_texto(conteudo), 4326  # KML é sempre WGS84


def _epsg_do_prj(texto: str) -> int | None:
    achado = re.search(r'AUTHORITY\["EPSG","(\d+)"\]\]\s*$', texto.strip())
    if achado:
        return int(achado.group(1))
    utm = re.search(r"UTM[_ ]zone[_ ](\d{1,2})([NS])", texto, re.IGNORECASE)
    if utm:
        zona, hemisferio = int(utm.group(1)), utm.group(2).upper()
        return (32700 if hemisferio == "S" else 32600) + zona
    if "GEOGCS" in texto and "PROJCS" not in texto:
        return 4326
    return None


def _shapefile(conteudo: bytes) -> tuple[dict, int | None]:
    import shapefile  # pyshp

    try:
        arquivo = zipfile.ZipFile(io.BytesIO(conteudo))
    except zipfile.BadZipFile:
        raise ErroGeometria("Envie o shapefile num .zip com os ficheiros .shp, .shx, .dbf (e .prj)")
    nomes = {n.lower().rsplit(".", 1)[-1]: n for n in arquivo.namelist() if "." in n and not n.startswith("__MACOSX")}
    if "shp" not in nomes:
        raise ErroGeometria("O .zip não contém nenhum ficheiro .shp")
    leitor = shapefile.Reader(
        shp=io.BytesIO(arquivo.read(nomes["shp"])),
        shx=io.BytesIO(arquivo.read(nomes["shx"])) if "shx" in nomes else None,
        dbf=io.BytesIO(arquivo.read(nomes["dbf"])) if "dbf" in nomes else None,
    )
    epsg = _epsg_do_prj(arquivo.read(nomes["prj"]).decode("utf-8", "ignore")) if "prj" in nomes else None
    geometrias = [forma.__geo_interface__ for forma in leitor.shapes() if forma.points]
    return _juntar(geometrias), epsg


def _juntar(geometrias: list[dict]) -> dict:
    """Junta várias geometrias num Polygon ou MultiPolygon."""
    poligonos: list = []
    for geometria in geometrias:
        tipo = geometria.get("type")
        if tipo == "Polygon":
            poligonos.append(geometria["coordinates"])
        elif tipo == "MultiPolygon":
            poligonos.extend(geometria["coordinates"])
        elif tipo == "GeometryCollection":
            sub = _juntar(geometria.get("geometries") or [])
            poligonos.extend([sub["coordinates"]] if sub["type"] == "Polygon" else sub["coordinates"])
    if not poligonos:
        raise ErroGeometria("O ficheiro não tem polígonos (a concessão e o contorno do alvo são áreas)")
    if len(poligonos) == 1:
        return {"type": "Polygon", "coordinates": poligonos[0]}
    return {"type": "MultiPolygon", "coordinates": poligonos}


# ---------------------------------------------------------------- conversão e medidas
def _aneis(geometria: dict) -> list[list]:
    if geometria["type"] == "Polygon":
        return geometria["coordinates"]
    return [anel for poligono in geometria["coordinates"] for anel in poligono]


def _mapear(geometria: dict, funcao) -> dict:
    def anel(pontos):
        return [list(funcao(p[0], p[1])) for p in pontos]
    if geometria["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": [anel(a) for a in geometria["coordinates"]]}
    return {"type": "MultiPolygon", "coordinates": [[anel(a) for a in pol] for pol in geometria["coordinates"]]}


def para_wgs84(geometria: dict, epsg: int | None) -> dict:
    pontos = [p for anel in _aneis(geometria) for p in anel]
    parece_utm = any(abs(p[0]) > 180 or abs(p[1]) > 90 for p in pontos)
    zona = zona_de_epsg(epsg)
    if parece_utm:
        if zona is None:
            raise ErroGeometria("As coordenadas estão em metros (UTM): indique o sistema de coordenadas "
                                "(ex.: WGS 84 / UTM 33S)")
        z, h = zona

        def converter(x, y):
            lat, lon = utm_para_geo(x, y, z, h)
            return round(lon, 7), round(lat, 7)
        geometria = _mapear(geometria, converter)
    elif zona is not None:
        raise ErroGeometria("Indicou um sistema UTM mas as coordenadas estão em graus: escolha WGS 84 (geográficas)")
    else:
        geometria = _mapear(geometria, lambda x, y: (round(x, 7), round(y, 7)))
    for anel in _aneis(geometria):
        for lon, lat in anel:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ErroGeometria("Coordenadas fora do intervalo válido depois da conversão")
    return geometria


def area_e_centro(geometria: dict) -> tuple[float, tuple[float, float]]:
    """Área (km²) calculada em UTM no fuso do centro, e centro (lat, lon) aproximado."""
    pontos = [p for anel in _aneis(geometria) for p in anel]
    lon_c = sum(p[0] for p in pontos) / len(pontos)
    lat_c = sum(p[1] for p in pontos) / len(pontos)
    area = 0.0
    poligonos = [geometria["coordinates"]] if geometria["type"] == "Polygon" else geometria["coordinates"]
    for poligono in poligonos:
        for indice, anel in enumerate(poligono):
            utm = [geo_para_utm(lat, lon)[:2] for lon, lat in anel]
            soma = sum(utm[i][0] * utm[(i + 1) % len(utm)][1] - utm[(i + 1) % len(utm)][0] * utm[i][1]
                       for i in range(len(utm)))
            area += abs(soma) / 2 * (1 if indice == 0 else -1)  # buracos subtraem
    return round(area / 1_000_000, 4), (round(lat_c, 7), round(lon_c, 7))


def importar(nome_ficheiro: str, conteudo: bytes, epsg_indicado: int | None = None) -> dict[str, Any]:
    nome = (nome_ficheiro or "").lower()
    if nome.endswith((".geojson", ".json")):
        geometria, epsg = _geojson(conteudo)
    elif nome.endswith(".kml"):
        geometria, epsg = _kml(conteudo, kmz=False)
    elif nome.endswith(".kmz"):
        geometria, epsg = _kml(conteudo, kmz=True)
    elif nome.endswith(".zip"):
        geometria, epsg = _shapefile(conteudo)
    elif nome.endswith(".shp"):
        raise ErroGeometria("Envie o shapefile num .zip (com .shp, .shx, .dbf e .prj)")
    else:
        raise ErroGeometria("Formato não suportado: use .zip (shapefile), .kml, .kmz ou .geojson")
    # o sistema escolhido pelo utilizador prevalece sobre o do ficheiro, excepto no KML (sempre WGS84)
    usado = epsg if nome.endswith((".kml", ".kmz")) else (epsg_indicado or epsg)
    wgs84 = para_wgs84(geometria, usado)
    area_km2, (lat, lon) = area_e_centro(wgs84)
    if area_km2 <= 0 or math.isnan(area_km2):
        raise ErroGeometria("O polígono não tem área")
    return {"geometria": wgs84, "area_km2": area_km2, "area_ha": round(area_km2 * 100, 2),
            "centro": {"latitude": lat, "longitude": lon}, "epsg_origem": usado,
            "vertices": sum(len(a) for a in _aneis(wgs84))}
