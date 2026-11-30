"""Resultados de diamantes e minerais indicadores — Fase 4 (F4-09, F4-12, F4-14, F4-15, F4-J1, F4-J2)."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DiamondResult, IndicatorMineral, PlantProcessing, Sample

CLASSES_DTC = [f"+{i}" for i in range(1, 24)]  # peneiras DTC +1 a +23
MINERAIS_INDICADORES = {
    "granada": "Granada (G9, G10, G11)",
    "ilmenite_picroilmenitica": "Ilmenite picroilmenítica",
    "cromio_diopsido": "Crómio-diópsido",
    "cromite": "Cromite",
    "olivina": "Olivina",
}
OXIDOS = ("cr2o3", "cao", "mgo", "tio2")


# ---------------------------------------------------------------- diamantes
def processamento_de(db: Session, resultado: DiamondResult) -> PlantProcessing | None:
    if resultado.processing_id:
        return db.get(PlantProcessing, resultado.processing_id)
    return db.scalar(select(PlantProcessing).where(PlantProcessing.sample_id == resultado.sample_id)
                     .order_by(PlantProcessing.data_entrada.desc()).limit(1))


def teores(db: Session, resultado: DiamondResult) -> dict:
    """F4-12: teor = ct ÷ massa tratada; teor por volume = ct ÷ volume da amostra.

    F4-J1: o teor (ct/t e ct/100 t) só é calculado se existir massa tratada e corte inferior.
    """
    amostra = db.get(Sample, resultado.sample_id)
    proc = processamento_de(db, resultado)
    massa = proc.massa_tratada_t if proc else None
    corte = proc.corte_inferior_mm if proc else None
    avisos: list[str] = []
    ct_t = ct_100t = None
    if massa and corte:
        ct_t = round(resultado.peso_total_ct / massa, 4)
        ct_100t = round(ct_t * 100, 2)
    else:
        falta = [n for n, v in (("massa tratada", massa), ("corte inferior", corte)) if not v]
        avisos.append(f"Teor não calculado: falta {' e '.join(falta)} no processamento em lavaria (F4-J1)")
    ct_m3 = round(resultado.peso_total_ct / amostra.volume_m3, 4) if amostra and amostra.volume_m3 else None
    dist = resultado.distribuicao or {}
    if dist:
        pedras = sum(int(c.get("pedras") or 0) for c in dist.values())
        quilates = sum(float(c.get("ct") or 0) for c in dist.values())
        if pedras != resultado.numero_pedras:
            avisos.append(f"A distribuição por peneira soma {pedras} pedras (total indicado: {resultado.numero_pedras})")
        if resultado.peso_total_ct and abs(quilates - resultado.peso_total_ct) > 0.01 * resultado.peso_total_ct + 0.005:
            avisos.append(f"A distribuição por peneira soma {quilates:g} ct (total indicado: {resultado.peso_total_ct:g} ct)")
    return {"corte_inferior_mm": corte, "massa_tratada_t": massa, "teor_ct_t": ct_t, "teor_ct_100t": ct_100t,
            "teor_ct_m3": ct_m3, "avisos": avisos}


def validar_distribuicao(dist: dict | None) -> dict | None:
    if not dist:
        return None
    limpa = {}
    for classe, valores in dist.items():
        if classe not in CLASSES_DTC:
            raise ValueError(f"Classe de peneira inválida «{classe}»: use +1 a +23 (DTC)")
        pedras = int(valores.get("pedras") or 0)
        ct = float(valores.get("ct") or 0)
        if pedras < 0 or ct < 0:
            raise ValueError("A distribuição por peneira não aceita valores negativos")
        if pedras or ct:
            limpa[classe] = {"pedras": pedras, "ct": round(ct, 4)}
    return limpa or None


def resumo_projecto(db: Session, company_id: str, project_id: str) -> dict:
    """F4-J2: teores agrupados por corte inferior — só se comparam teores com o mesmo corte."""
    resultados = list(db.scalars(
        select(DiamondResult).join(Sample, Sample.id == DiamondResult.sample_id)
        .where(DiamondResult.company_id == company_id, Sample.project_id == project_id, Sample.eliminado_em.is_(None))))
    grupos: dict[float | None, dict] = defaultdict(lambda: {"amostras": 0, "pedras": 0, "ct": 0.0, "massa_t": 0.0})
    dtc: dict[str, dict] = defaultdict(lambda: {"pedras": 0, "ct": 0.0})
    for r in resultados:
        t = teores(db, r)
        g = grupos[t["corte_inferior_mm"]]
        g["amostras"] += 1
        g["pedras"] += r.numero_pedras
        g["ct"] += r.peso_total_ct
        g["massa_t"] += t["massa_tratada_t"] or 0
        for classe, v in (r.distribuicao or {}).items():
            dtc[classe]["pedras"] += int(v.get("pedras") or 0)
            dtc[classe]["ct"] += float(v.get("ct") or 0)
    por_corte = []
    for corte, g in sorted(grupos.items(), key=lambda i: (i[0] is None, i[0] or 0)):
        teor = round(g["ct"] / g["massa_t"] * 100, 2) if corte and g["massa_t"] else None  # ponderado pela massa
        por_corte.append({"corte_inferior_mm": corte, **{k: round(v, 3) if isinstance(v, float) else v for k, v in g.items()},
                          "teor_medio_ct_100t": teor})
    cortes = [c["corte_inferior_mm"] for c in por_corte if c["corte_inferior_mm"]]
    avisos = []
    if len(cortes) > 1:
        avisos.append("Há resultados com cortes inferiores diferentes "
                      f"({', '.join(f'{c:g} mm' for c in cortes)}): os teores só são comparáveis dentro do mesmo corte (F4-J2)")
    return {"por_corte": por_corte, "distribuicao": [{"classe": c, **dtc[c]} for c in CLASSES_DTC if c in dtc],
            "avisos": avisos}


# ---------------------------------------------------------------- minerais indicadores
def classificar_granada(cr2o3: float | None, cao: float | None) -> str | None:
    """F4-14: classificação automática G10 a partir de Cr2O3 vs CaO (gráfico de Grütter).

    G10 (harzburgítica, a mais associada a diamante): Cr2O3 ≥ 1 % e CaO abaixo da linha
    CaO = 3,375 + 0,25 × Cr2O3. Acima da linha (G9 lherzolítica e outras) fica «fora de G10».
    A geóloga pode sobrepor a classificação à mão (G9, G11, ...).
    """
    if cr2o3 is None or cao is None:
        return None
    if cr2o3 < 1:
        return "baixo Cr"
    return "G10" if cao < 3.375 + 0.25 * cr2o3 else "fora de G10"


def validar_analises(analises: list | None) -> list | None:
    if not analises:
        return None
    limpas = []
    for i, grao in enumerate(analises, start=1):
        linha = {"grao": str(grao.get("grao") or i)}
        for oxido in OXIDOS:
            valor = grao.get(oxido)
            if valor in (None, ""):
                linha[oxido] = None
                continue
            valor = float(valor)
            if not 0 <= valor <= 100:
                raise ValueError(f"Grão {linha['grao']}: {oxido.upper()} tem de estar entre 0 e 100 %")
            linha[oxido] = valor
        limpas.append(linha)
    return limpas


def detalhe_indicador(db: Session, registo: IndicatorMineral) -> dict:
    amostra = db.get(Sample, registo.sample_id)
    massa = registo.massa_kg or (amostra.massa_seca_kg if amostra else None)
    abundancia = round(registo.contagem_graos / massa, 3) if massa else None
    analises = []
    for grao in registo.analises or []:
        classe = classificar_granada(grao.get("cr2o3"), grao.get("cao")) if registo.mineral == "granada" else None
        analises.append({**grao, "classificacao_auto": classe})
    return {
        "massa_usada_kg": massa,
        "abundancia_graos_kg": abundancia,
        "abundancia_graos_10kg": round(abundancia * 10, 2) if abundancia is not None else None,
        "analises": analises,
        "graos_g10": sum(1 for a in analises if a.get("classificacao_auto") == "G10"),
    }
