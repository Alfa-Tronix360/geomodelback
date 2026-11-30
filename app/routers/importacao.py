"""Importação de dados geológicos a partir de CSV ou XLSX."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common import paginar
from app.database import get_db
from app.deps import Contexto, exige, exigir_empresa
from app.models import ImportLog, User
from app.schemas import ImportacaoSaida, Pagina, RegistoImportacaoSaida
from app.services.importacao import (
    ALIASES, COLUNAS_EXTRA, ROTULOS, erros_csv, modelo_csv, processar,
)

router = APIRouter(prefix="/imports", tags=["Importação"])

ORDEM = ("drill_holes", "surveys", "samples", "surface_samples", "assays", "lithologies", "targets", "plant",
         "diamonds", "indicators")


@router.get("/entities", summary="Entidades e campos suportados na importação")
def entidades(ctx: Contexto = Depends(exige("imports", "view"))):
    return [{
        "entidade": canonica,
        "rotulo": ROTULOS[canonica],
        "campos": list(ALIASES[canonica].keys()) + COLUNAS_EXTRA.get(canonica, []),
        "aliases": {campo: list(aliases) for campo, aliases in ALIASES[canonica].items()},
        "formatos": ["csv", "xlsx"],
    } for canonica in ORDEM]


@router.get("/modelo/{entidade}", summary="Modelo CSV (cabeçalhos) de uma entidade (F6-13)")
def modelo(entidade: str, ctx: Contexto = Depends(exige("imports", "view"))):
    canonica, texto = modelo_csv(entidade.removesuffix(".csv"))
    return Response(("﻿" + texto).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="modelo_{canonica}.csv"'})


@router.get("/registos", response_model=Pagina[RegistoImportacaoSaida], summary="Importações feitas (F6-12)")
def registos(skip: int = 0, limit: int = 50, ctx: Contexto = Depends(exige("imports", "view")),
             db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    consulta = select(ImportLog).where(ImportLog.company_id == company_id).order_by(ImportLog.criado_em.desc())
    total, itens = paginar(db, consulta, skip, limit)
    nomes = {u.id: u.nome for u in db.scalars(select(User).where(User.id.in_({i.user_id for i in itens if i.user_id})))}
    saida = []
    for i in itens:
        r = RegistoImportacaoSaida.model_validate(i)
        r.num_erros = len(i.erros or [])
        r.utilizador_nome = nomes.get(i.user_id)
        saida.append(r)
    return {"total": total, "items": saida}


@router.get("/registos/{registo_id}/erros.csv", summary="Relatório de erros de uma importação (F6-12)")
def registo_erros(registo_id: str, ctx: Contexto = Depends(exige("imports", "view")), db: Session = Depends(get_db)):
    company_id = exigir_empresa(ctx)
    registo = db.get(ImportLog, registo_id)
    if registo is None or registo.company_id != company_id:
        raise HTTPException(404, "Importação não encontrada")
    nome = "".join(c if c.isalnum() or c in "-_." else "_" for c in registo.ficheiro.rsplit(".", 1)[0])
    return Response(("﻿" + erros_csv(registo.erros or [])).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="erros_{nome}.csv"'})


@router.post("/preview/{entidade}", response_model=ImportacaoSaida,
             summary="Pré-visualizar importação sem gravar")
async def previa(entidade: str, ficheiro: UploadFile = File(...),
                 ctx: Contexto = Depends(exige("imports", "view")),
                 db: Session = Depends(get_db)):
    conteudo = await ficheiro.read()
    return processar(db, ctx, entidade, ficheiro.filename or "dados.csv", conteudo,
                     confirmar=False)


@router.post("/{entidade}", response_model=ImportacaoSaida,
             summary="Importar e gravar dados")
async def importar(entidade: str, ficheiro: UploadFile = File(...),
                   ctx: Contexto = Depends(exige("imports", "import")),
                   db: Session = Depends(get_db)):
    conteudo = await ficheiro.read()
    return processar(db, ctx, entidade, ficheiro.filename or "dados.csv", conteudo,
                     confirmar=True)
