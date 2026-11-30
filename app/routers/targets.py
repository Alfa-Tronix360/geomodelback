"""Alvos / corpos kimberlíticos (§5A.A) — Fase 3 (F3-03 a F3-06), e importação de geometrias (F3-01)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.common import paginar
from app.database import get_db
from app.deps import Contexto, contexto_actual, exige, exigir_empresa
from app.models import DrillHole, Project, Sample, Target, agora
from app.schemas import Pagina
from app.services import localizacao
from app.services.auditoria import auditar, serializar
from app.services.catalogos import itens
from app.services.geo import validar_geojson
from app.services.geometria import ErroGeometria, area_e_centro, importar

router = APIRouter(tags=["Alvos e geometria"])

ORIGENS = {
    "geofisica_magnetica": "Geofísica — magnética",
    "geofisica_gravimetria": "Geofísica — gravimetria",
    "geofisica_em": "Geofísica — electromagnética (EM)",
    "geoquimica": "Geoquímica",
    "minerais_indicadores": "Minerais indicadores",
    "visual": "Visual",
}
# Anomalia → Testada → Kimberlito confirmado → Mineralizado / Estéril / Descartado
ESTADOS = {
    "anomalia": "Anomalia", "testada": "Testada", "kimberlito_confirmado": "Kimberlito confirmado",
    "mineralizado": "Mineralizado", "esteril": "Estéril", "descartado": "Descartado",
}
PRIORIDADES = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}

Origem = Literal["geofisica_magnetica", "geofisica_gravimetria", "geofisica_em", "geoquimica",
                 "minerais_indicadores", "visual"]
EstadoAlvo = Literal["anomalia", "testada", "kimberlito_confirmado", "mineralizado", "esteril", "descartado"]
Prioridade = Literal["alta", "media", "baixa"]


class AlvoCriar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: str
    codigo: str = Field(min_length=1, max_length=60, description="Ex.: Luax075")
    nome: str | None = Field(None, max_length=160)
    origem: Origem
    sistema_coordenadas: str | None = Field(None, max_length=40)
    centro_x: float | None = None
    centro_y: float | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    contorno: dict | None = None
    area_ha: float | None = Field(None, ge=0)
    estado: EstadoAlvo = "anomalia"
    prioridade: Prioridade = "media"
    descricao: str | None = None


class AlvoActualizar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    codigo: str | None = Field(None, min_length=1, max_length=60)
    nome: str | None = Field(None, max_length=160)
    origem: Origem | None = None
    sistema_coordenadas: str | None = Field(None, max_length=40)
    centro_x: float | None = None
    centro_y: float | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    contorno: dict | None = None
    area_ha: float | None = Field(None, ge=0)
    estado: EstadoAlvo | None = None
    prioridade: Prioridade | None = None
    descricao: str | None = None


class AlvoSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    company_id: str
    project_id: str
    codigo: str
    nome: str | None
    origem: str
    sistema_coordenadas: str | None
    centro_x: float | None
    centro_y: float | None
    latitude: float | None
    longitude: float | None
    contorno: dict | None
    area_ha: float | None
    estado: str
    prioridade: str
    descricao: str | None
    criado_em: datetime
    actualizado_em: datetime
    num_furos: int = 0
    num_amostras: int = 0


def _obter(db: Session, company_id: str, target_id: str) -> Target:
    alvo = db.get(Target, target_id)
    if alvo is None or alvo.company_id != company_id or alvo.eliminado_em is not None:
        raise HTTPException(404, "Alvo não encontrado")
    return alvo


def _saida(db: Session, alvo: Target) -> AlvoSaida:
    saida = AlvoSaida.model_validate(alvo)
    saida.num_furos = db.scalar(select(func.count()).select_from(DrillHole).where(
        DrillHole.target_id == alvo.id, DrillHole.eliminado_em.is_(None))) or 0
    saida.num_amostras = db.scalar(select(func.count()).select_from(Sample).where(
        Sample.target_id == alvo.id, Sample.eliminado_em.is_(None))) or 0
    return saida


def _contorno(valores: dict) -> None:
    """Contorno em GeoJSON WGS84; a área (ha) e o centro são calculados quando faltam."""
    contorno = valores.get("contorno")
    if not contorno:
        return
    validar_geojson(contorno)
    if contorno.get("type") not in ("Polygon", "MultiPolygon"):
        raise HTTPException(422, "O contorno do alvo tem de ser um polígono")
    area_km2, (lat, lon) = area_e_centro(contorno)
    if valores.get("area_ha") is None:
        valores["area_ha"] = round(area_km2 * 100, 2)
    if valores.get("latitude") is None and valores.get("centro_x") is None:
        valores["latitude"], valores["longitude"] = lat, lon


def _localizar(db: Session, company_id: str, valores: dict) -> None:
    try:
        localizacao.resolver(db, company_id, valores, campos_xy=("centro_x", "centro_y"))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/targets/opcoes", summary="Listas de origem, estado e prioridade dos alvos")
def opcoes(ctx: Contexto = Depends(contexto_actual)):
    return {"origens": ORIGENS, "estados": ESTADOS, "prioridades": PRIORIDADES,
            "metodos_levantamento": list(localizacao.METODOS_LEVANTAMENTO)}


@router.get("/targets", response_model=Pagina[AlvoSaida], summary="Listar alvos")
def listar(project_id: str | None = None, estado: str | None = None, q: str | None = None,
           skip: int = 0, limit: int = 100,
           ctx: Contexto = Depends(exige("targets", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    consulta = select(Target).where(Target.company_id == company_id, Target.eliminado_em.is_(None))
    if project_id:
        consulta = consulta.where(Target.project_id == project_id)
    if estado:
        consulta = consulta.where(Target.estado == estado)
    if q:
        termo = f"%{q.strip()}%"
        consulta = consulta.where(or_(Target.codigo.ilike(termo), Target.nome.ilike(termo)))
    total, items = paginar(db, consulta.order_by(Target.codigo), skip, limit)
    return {"total": total, "items": [_saida(db, a) for a in items]}


@router.post("/targets", response_model=AlvoSaida, status_code=201, summary="Criar alvo")
def criar(dados: AlvoCriar, ctx: Contexto = Depends(exige("targets", "create")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    projeto = db.get(Project, dados.project_id)
    if projeto is None or projeto.company_id != company_id or projeto.eliminado_em is not None:
        raise HTTPException(422, "O projecto indicado não existe na empresa")
    if db.scalar(select(Target).where(Target.company_id == company_id,
                                      func.lower(Target.codigo) == dados.codigo.lower())):
        raise HTTPException(409, f"Já existe um alvo com o código {dados.codigo}")
    valores = dados.model_dump()
    _contorno(valores)
    _localizar(db, company_id, valores)
    alvo = Target(company_id=company_id, **valores)
    db.add(alvo)
    db.flush()
    auditar(db, ctx, "criar", "target", alvo.id, depois=serializar(alvo))
    db.commit()
    return _saida(db, alvo)


@router.get("/targets/{target_id}", response_model=AlvoSaida, summary="Consultar alvo")
def obter(target_id: str, ctx: Contexto = Depends(exige("targets", "view")), db: Session = Depends(get_db)):
    return _saida(db, _obter(db, exigir_empresa(ctx), target_id))


@router.patch("/targets/{target_id}", response_model=AlvoSaida, summary="Actualizar alvo")
def actualizar(target_id: str, dados: AlvoActualizar, ctx: Contexto = Depends(exige("targets", "edit")),
               db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    alvo = _obter(db, company_id, target_id)
    alteracoes = dados.model_dump(exclude_unset=True)
    if "codigo" in alteracoes and alteracoes["codigo"].lower() != alvo.codigo.lower():
        if db.scalar(select(Target).where(Target.company_id == company_id,
                                          func.lower(Target.codigo) == alteracoes["codigo"].lower())):
            raise HTTPException(409, f"Já existe um alvo com o código {alteracoes['codigo']}")
    if "contorno" in alteracoes:
        _contorno(alteracoes)
    chaves = {"centro_x", "centro_y", "latitude", "longitude", "sistema_coordenadas"}
    if chaves & alteracoes.keys():
        loc = {c: alteracoes.get(c, getattr(alvo, c)) for c in chaves}
        mudou_ll = {"latitude", "longitude"} & alteracoes.keys()
        mudou_xy = {"centro_x", "centro_y"} & alteracoes.keys()
        if mudou_ll and not mudou_xy:
            loc["centro_x"] = loc["centro_y"] = None
        elif mudou_xy and not mudou_ll:
            loc["latitude"] = loc["longitude"] = None
        elif "sistema_coordenadas" in alteracoes and not mudou_xy:
            loc["centro_x"] = loc["centro_y"] = None
        _localizar(db, company_id, loc)
        alteracoes.update(loc)
    antes = serializar(alvo)
    for campo, valor in alteracoes.items():
        setattr(alvo, campo, valor)
    auditar(db, ctx, "actualizar", "target", alvo.id, antes=antes, depois=serializar(alvo))
    db.commit()
    return _saida(db, alvo)


@router.delete("/targets/{target_id}", status_code=204, summary="Eliminar alvo")
def eliminar(target_id: str, ctx: Contexto = Depends(exige("targets", "delete")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    alvo = _obter(db, company_id, target_id)
    furos = db.scalar(select(func.count()).select_from(DrillHole).where(
        DrillHole.target_id == alvo.id, DrillHole.eliminado_em.is_(None))) or 0
    if furos:
        raise HTTPException(409, f"O alvo tem {furos} furo(s) ligados: mude o estado para «Descartado» em vez de o apagar")
    antes = serializar(alvo)
    alvo.eliminado_em = agora()
    for amostra in db.scalars(select(Sample).where(Sample.target_id == alvo.id)):
        amostra.target_id = None
    auditar(db, ctx, "eliminar", "target", alvo.id, antes=antes)
    db.commit()


# ---------------------------------------------------------------- F3-01: importar geometria
@router.post("/geometria/importar", summary="Ler um polígono de SHP (.zip), KML/KMZ ou GeoJSON")
async def importar_geometria(ficheiro: UploadFile = File(...), sistema_coordenadas: str | None = Form(None),
                             ctx: Contexto = Depends(contexto_actual), db: Session = Depends(get_db)):
    """Devolve o polígono em GeoJSON WGS84, a área e o centro. Não grava nada: o ecrã aplica o
    resultado ao projecto, a uma área ou ao contorno de um alvo."""
    company_id = exigir_empresa(ctx)
    epsg = None
    codigo = None
    if sistema_coordenadas:
        alvo = sistema_coordenadas.strip().lower()
        sistema = next((s for s in itens(db, company_id, "sistema_coordenadas")
                        if alvo in (s.codigo.lower(), s.nome.lower())), None)
        if sistema is None:
            raise HTTPException(422, f"Sistema de coordenadas «{sistema_coordenadas}» não está no catálogo")
        epsg, codigo = (sistema.atributos or {}).get("epsg"), sistema.codigo
    conteudo = await ficheiro.read()
    if len(conteudo) > 20 * 1024 * 1024:
        raise HTTPException(413, "Ficheiro demasiado grande (máximo 20 MB)")
    try:
        resultado = importar(ficheiro.filename or "", conteudo, epsg)
    except ErroGeometria as exc:
        raise HTTPException(422, str(exc))
    if codigo is None and resultado["epsg_origem"]:
        codigo = next((s.codigo for s in itens(db, company_id, "sistema_coordenadas")
                       if (s.atributos or {}).get("epsg") == resultado["epsg_origem"]), None)
    resultado["sistema_coordenadas"] = codigo
    return resultado
