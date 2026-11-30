"""Menu Catálogos (dados mestre) — Fase 2 (F2-01 a F2-13).

Ler os catálogos só exige pertencer à empresa (todos os formulários precisam das listas);
criar, editar e apagar exige as permissões do módulo ``catalogs``.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import Contexto, contexto_actual, exige, exigir_empresa
from app.models import AssayResult, CatalogItem, DrillInterval, Project
from app.services.auditoria import auditar, serializar
from app.services.catalogos import TIPOS, alinhar_projectos, semear_catalogos, validar_atributos

router = APIRouter(prefix="/catalogs", tags=["Catálogos"])


class ItemCriar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tipo: str
    codigo: str = Field(min_length=1, max_length=60)
    nome: str = Field(min_length=1, max_length=160)
    descricao: str | None = None
    ordem: int = 0
    activo: bool = True
    atributos: dict | None = None


class ItemActualizar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    codigo: str | None = Field(None, min_length=1, max_length=60)
    nome: str | None = Field(None, min_length=1, max_length=160)
    descricao: str | None = None
    ordem: int | None = None
    activo: bool | None = None
    atributos: dict | None = None


class ItemSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    tipo: str
    codigo: str
    nome: str
    descricao: str | None
    ordem: int
    activo: bool
    atributos: dict | None


def _obter(db: Session, company_id: str, item_id: str) -> CatalogItem:
    item = db.get(CatalogItem, item_id)
    if item is None or item.company_id != company_id:
        raise HTTPException(404, "Item de catálogo não encontrado")
    return item


def _atributos(db: Session, company_id: str, tipo: str, atributos: dict | None) -> dict:
    try:
        return validar_atributos(db, company_id, tipo, atributos)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


def _codigo_livre(db: Session, company_id: str, tipo: str, codigo: str, ignorar: str | None = None) -> None:
    consulta = select(CatalogItem).where(CatalogItem.company_id == company_id, CatalogItem.tipo == tipo,
                                         func.lower(CatalogItem.codigo) == codigo.lower())
    if ignorar:
        consulta = consulta.where(CatalogItem.id != ignorar)
    if db.scalar(consulta.limit(1)):
        raise HTTPException(409, f"Já existe um item com o código «{codigo}» neste catálogo")


def _em_uso(db: Session, company_id: str, item: CatalogItem) -> int:
    """Quantos registos usam o item (para não apagar listas de que os dados dependem)."""
    if item.tipo == "mineral":
        return db.scalar(select(func.count()).select_from(Project).where(
            Project.company_id == company_id, Project.eliminado_em.is_(None),
            func.lower(Project.mineral).in_([item.nome.lower(), item.codigo.lower()]))) or 0
    if item.tipo == "alteracao":
        return db.scalar(select(func.count()).select_from(DrillInterval).where(
            DrillInterval.company_id == company_id,
            func.lower(DrillInterval.alteracao).in_([item.nome.lower(), item.codigo.lower()]))) or 0
    if item.tipo == "parametro":
        atributos = item.atributos or {}
        return db.scalar(select(func.count()).select_from(AssayResult).where(
            AssayResult.company_id == company_id,
            func.lower(AssayResult.parametro) == str(atributos.get("parametro", "")).lower(),
            func.lower(func.coalesce(AssayResult.metodo, "")) == str(atributos.get("metodo", "")).lower(),
        )) or 0
    return 0


@router.get("/tipos", summary="Tipos de catálogo e os seus campos")
def tipos(ctx: Contexto = Depends(contexto_actual)):
    exigir_empresa(ctx)
    return [{"tipo": tipo, **definicao} for tipo, definicao in TIPOS.items()]


@router.get("", response_model=list[ItemSaida], summary="Itens de um catálogo")
def listar(tipo: str | None = None, incluir_inactivos: bool = False, q: str | None = None,
           ctx: Contexto = Depends(contexto_actual), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    consulta = select(CatalogItem).where(CatalogItem.company_id == company_id)
    if tipo:
        if tipo not in TIPOS:
            raise HTTPException(422, f"Tipo de catálogo desconhecido: {tipo}")
        consulta = consulta.where(CatalogItem.tipo == tipo)
    if not incluir_inactivos:
        consulta = consulta.where(CatalogItem.activo.is_(True))
    if q:
        termo = f"%{q.strip()}%"
        consulta = consulta.where(or_(CatalogItem.nome.ilike(termo), CatalogItem.codigo.ilike(termo)))
    return list(db.scalars(consulta.order_by(CatalogItem.tipo, CatalogItem.ordem, CatalogItem.nome)))


@router.post("", response_model=ItemSaida, status_code=201, summary="Criar item de catálogo")
def criar(dados: ItemCriar, ctx: Contexto = Depends(exige("catalogs", "create")),
          db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    atributos = _atributos(db, company_id, dados.tipo, dados.atributos)
    _codigo_livre(db, company_id, dados.tipo, dados.codigo)
    item = CatalogItem(company_id=company_id, **dados.model_dump(exclude={"atributos"}), atributos=atributos)
    db.add(item)
    db.flush()
    auditar(db, ctx, "criar", "catalog_item", item.id, depois=serializar(item))
    db.commit()
    return item


@router.post("/repor-padrao", summary="Preencher catálogos vazios com as listas iniciais")
def repor_padrao(ctx: Contexto = Depends(exige("catalogs", "create")), db: Session = Depends(get_db)):
    criados = semear_catalogos(db, exigir_empresa(ctx))
    db.commit()
    return {"criados": criados}


@router.patch("/{item_id}", response_model=ItemSaida, summary="Actualizar item de catálogo")
def actualizar(item_id: str, dados: ItemActualizar, ctx: Contexto = Depends(exige("catalogs", "edit")),
               db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    item = _obter(db, company_id, item_id)
    alteracoes = dados.model_dump(exclude_unset=True)
    if "codigo" in alteracoes:
        _codigo_livre(db, company_id, item.tipo, alteracoes["codigo"], ignorar=item.id)
    if "atributos" in alteracoes:
        alteracoes["atributos"] = _atributos(db, company_id, item.tipo, alteracoes["atributos"])
    if ("nome" in alteracoes or "codigo" in alteracoes or "atributos" in alteracoes) \
            and item.tipo in ("mineral", "alteracao", "parametro") and _em_uso(db, company_id, item):
        mudou = any(alteracoes.get(c, getattr(item, c)) != getattr(item, c) for c in ("nome", "codigo"))
        if item.tipo == "parametro" and "atributos" in alteracoes:
            antigo = item.atributos or {}
            mudou = mudou or any(alteracoes["atributos"].get(c) != antigo.get(c)
                                 for c in ("parametro", "metodo", "unidade"))
        if mudou:
            raise HTTPException(409, "Este item já é usado em registos: não pode mudar o nome/código "
                                     "(ou parâmetro, método e unidade). Desactive-o e crie um novo.")
    antes = serializar(item)
    for campo, valor in alteracoes.items():
        setattr(item, campo, valor)
    if item.tipo == "mineral":  # F4-00: o tipo de commodity dos projectos acompanha o catálogo
        alinhar_projectos(db, company_id)
    auditar(db, ctx, "actualizar", "catalog_item", item.id, antes=antes, depois=serializar(item))
    db.commit()
    return item


@router.delete("/{item_id}", status_code=204, summary="Apagar item de catálogo")
def eliminar(item_id: str, ctx: Contexto = Depends(exige("catalogs", "delete")),
             db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    item = _obter(db, company_id, item_id)
    usos = _em_uso(db, company_id, item)
    if usos:
        raise HTTPException(409, f"Este item é usado em {usos} registo(s). Desactive-o em vez de o apagar.")
    auditar(db, ctx, "eliminar", "catalog_item", item.id, antes=serializar(item))
    db.delete(item)
    db.commit()
