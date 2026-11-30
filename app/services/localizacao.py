"""Localização com sistema de coordenadas — Fase 3 (F3-02).

Furos (colar), alvos e, mais tarde, amostras de superfície guardam latitude/longitude WGS84 e
X/Y no sistema escolhido do catálogo. A regra:

- com X/Y é obrigatório indicar o sistema (o fuso UTM não se adivinha);
- só com latitude/longitude, o sistema UTM do fuso é escolhido sozinho e o X/Y é calculado;
- com X/Y num sistema UTM e sem latitude/longitude, estas são calculadas;
- com ambos, têm de coincidir (diferença até 10 m), para não haver posições contraditórias.

Empresas sem catálogo de sistemas de coordenadas mantêm o comportamento antigo.
"""
from __future__ import annotations

import math

from sqlalchemy.orm import Session

from app.services.catalogos import itens
from app.services.coordenadas import completar_coordenadas, geo_para_utm, utm_para_geo, zona_de_epsg

METODOS_LEVANTAMENTO = ("GPS", "DGPS", "Estação total")
TOLERANCIA_M = 10.0


def metodo_levantamento(valor: str | None) -> str | None:
    if valor is None or not str(valor).strip():
        return None
    alvo = str(valor).strip().lower().replace("ç", "c").replace("ã", "a")
    for metodo in METODOS_LEVANTAMENTO:
        if alvo == metodo.lower().replace("ç", "c").replace("ã", "a"):
            return metodo
    raise ValueError(f"Método de levantamento inválido: use {', '.join(METODOS_LEVANTAMENTO)}")


def resolver(db: Session, company_id: str, valores: dict, campos_xy: tuple[str, str] = ("x", "y")) -> dict:
    """Completa e confere x/y, latitude/longitude e sistema_coordenadas em ``valores``."""
    cx, cy = campos_xy
    sistemas = itens(db, company_id, "sistema_coordenadas")
    if not sistemas:
        if valores.get("latitude") is not None and valores.get("longitude") is not None \
                and (valores.get(cx) is None or valores.get(cy) is None):
            valores[cx], valores[cy], _, _ = geo_para_utm(valores["latitude"], valores["longitude"])
        return valores

    codigo = (valores.get("sistema_coordenadas") or "").strip()
    sistema = None
    if codigo:
        alvo = codigo.lower()
        sistema = next((s for s in sistemas if alvo in (s.codigo.lower(), s.nome.lower())), None)
        if sistema is None:
            raise ValueError(f"Sistema de coordenadas «{codigo}» não está no catálogo")
        valores["sistema_coordenadas"] = sistema.codigo

    tem_xy = valores.get(cx) is not None and valores.get(cy) is not None
    tem_ll = valores.get("latitude") is not None and valores.get("longitude") is not None

    if sistema is None:
        if tem_xy:
            raise ValueError("Indique o sistema de coordenadas do X/Y (ex.: WGS 84 / UTM 33S)")
        if not tem_ll:
            return valores
        x, y, zona, hemisferio = geo_para_utm(valores["latitude"], valores["longitude"])
        epsg = (32700 if hemisferio == "S" else 32600) + zona
        sistema = next((s for s in sistemas if (s.atributos or {}).get("epsg") == epsg), None)
        valores[cx], valores[cy] = x, y
        if sistema is not None:
            valores["sistema_coordenadas"] = sistema.codigo
        return valores

    zona = zona_de_epsg((sistema.atributos or {}).get("epsg"))
    if zona is None:  # geográficas (WGS 84)
        if tem_xy and not tem_ll:
            raise ValueError(f"Com {sistema.nome} indique a latitude e a longitude")
        if tem_ll:
            valores[cx], valores[cy], _, _ = geo_para_utm(valores["latitude"], valores["longitude"])
        return valores

    z, hemisferio = zona
    if tem_ll:
        x, y, _, _ = geo_para_utm(valores["latitude"], valores["longitude"], zona=z)
        if hemisferio == "N" and valores["latitude"] < 0:
            raise ValueError(f"A latitude é do hemisfério sul mas o sistema é {sistema.nome}")
        if tem_xy:
            distancia = math.hypot(x - valores[cx], y - valores[cy])
            if distancia > TOLERANCIA_M:
                raise ValueError(
                    f"O X/Y e a latitude/longitude não coincidem em {sistema.nome} "
                    f"(diferença de {distancia:,.0f} m). Corrija um deles ou apague um para ser calculado.")
        else:
            valores[cx], valores[cy] = x, y
    elif tem_xy:
        valores["latitude"], valores["longitude"] = utm_para_geo(valores[cx], valores[cy], z, hemisferio)
        if not (-90 <= valores["latitude"] <= 90 and -180 <= valores["longitude"] <= 180):
            raise ValueError("X/Y fora do sistema indicado")
    return valores


__all__ = ["METODOS_LEVANTAMENTO", "metodo_levantamento", "resolver", "completar_coordenadas"]
