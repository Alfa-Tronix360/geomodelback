"""Aplicação FastAPI do CLACS GeoModel."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import Base, engine
from app.services.arranque import preparar_base_de_dados
from app.services.auditoria import ip_do_pedido, ip_pedido
from app.services import estados  # noqa: F401  (estados automáticos de furos e projectos)
from app.routers import (
    assays, audit, auth, catalogs, cena3d, companies, diamantes, lavaria, dashboard, drill_holes, importacao, laboratories,
    metodologia, models3d, notificacoes, projects, relatorios, resources, samples, targets, users,
)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_criar_tabelas:
        Base.metadata.create_all(bind=engine)
        preparar_base_de_dados()
    yield


app = FastAPI(
    title=settings.app_nome,
    description=(
        "Backend multiempresa para gestão de dados de geologia mineira: projectos, "
        "sondagens, amostras, resultados laboratoriais, modelação 3D, estimativa de "
        "recursos, dashboard e auditoria."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins= ["http://localhost:5173",
        "https://geomodelfront.vercel.app",],
    # O wildcard é incompatível com credenciais; em desenvolvimento usamos Authorization.
    allow_credentials="*" not in settings.origens,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def registar_ip(request: Request, call_next):
    """F1-11: guarda o IP do pedido para o registo de auditoria."""
    token = ip_pedido.set(ip_do_pedido(request))
    try:
        return await call_next(request)
    finally:
        ip_pedido.reset(token)


for router in (
    auth.router, companies.router, users.router, projects.router, drill_holes.router,
    samples.router, laboratories.router, assays.router, models3d.router, resources.router,
    dashboard.router, audit.router, importacao.router, cena3d.router, notificacoes.router,
    catalogs.router, targets.router, lavaria.router, diamantes.router, metodologia.router,
    relatorios.router,
):
    app.include_router(router)


@app.exception_handler(RequestValidationError)
async def validacao_personalizada(_request: Request, exc: RequestValidationError):
    """Mantém os erros de validação legíveis em português."""
    erros = []
    for erro in exc.errors():
        campo = ".".join(str(parte) for parte in erro.get("loc", ()) if parte != "body")
        mensagem = erro.get("msg", "valor inválido").removeprefix("Value error, ")
        erros.append({"campo": campo or "corpo", "mensagem": mensagem})
    return JSONResponse(status_code=422, content={"detail": erros})


@app.get("/", tags=["Sistema"], summary="Identificação do serviço")
def raiz():
    return {
        "servico": settings.app_nome,
        "versao": "1.0.0",
        "documentacao": "/docs",
        "estado": "operacional",
    }


@app.get("/health", tags=["Sistema"], summary="Verificação de saúde")
def saude():
    return {"estado": "ok"}
