"""Esquemas de entrada e saída da API (Pydantic v2)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")

EstadoProjecto = Literal["planeado", "activo", "suspenso", "encerrado"]
EstadoFuro = Literal["planeado", "em_sondagem", "concluido", "abandonado"]
TipoFuro = Literal["diamantado", "rc", "percussao", "rotativo", "outro"]
TipoAmostra = Literal["testemunho", "rocha", "solo", "sedimento", "aluviao", "volumetrica", "mini_bulk",
                      "minerais_indicadores", "outro"]
QaqcTipo = Literal["normal", "duplicado", "branco", "padrao"]
DestinoAmostra = Literal["lavaria_geologica", "ct", "laboratorio_externo"]


class Custodia(BaseModel):
    """F4-07: cadeia de custódia — quem entregou, quem recebeu, data e selos."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    entregue_por: str | None = None
    recebido_por: str | None = None
    data: date | None = None
    selos: str | None = None
EstadoAmostra = Literal["registada", "enviada", "recebida", "analisada", "rejeitada"]
EstadoResultado = Literal["preliminar", "validado", "rejeitado"]
EstadoModelo = Literal["rascunho", "validado", "arquivado"]
TipoModelo = Literal["superficie", "solido", "bloco", "combinado"]
FormatoModelo = Literal["obj", "stl", "las", "geojson", "dxf", "shp", "00t", "outro"]
SoftwareModelo = Literal["leapfrog", "micromine", "surpac", "datamine", "outro"]  # F6-15
GrauAlteracao = Literal["fresco", "fraco", "moderado", "forte", "completo"]  # FX-I-02
ContactoIntervalo = Literal["topo_kimberlito", "base_cobertura"]  # FX-I-03
EstadoEstimativa = Literal["rascunho", "validado", "aprovado", "rejeitado"]
MetodoEstimativa = Literal["idw", "kriging", "vizinho_mais_proximo", "manual"]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Saida(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Pagina(BaseModel, Generic[T]):
    total: int
    items: list[T]


# ---------------------------------------------------------------- autenticação e empresas
class LoginIn(Entrada):
    email: str = Field(min_length=3, max_length=160)
    senha: str = Field(min_length=1, max_length=200)


class EmpresaResumo(Saida):
    id: str
    nome: str
    slug: str


class EmpresaCriar(Entrada):
    nome: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    nif: str | None = None
    pais: str = "Angola"
    provincia: str | None = None
    cidade: str | None = None
    moeda: str = "AOA"
    fuso_horario: str = "Africa/Luanda"


class EmpresaActualizar(Entrada):
    nome: str | None = Field(None, min_length=2, max_length=160)
    nif: str | None = None
    pais: str | None = None
    provincia: str | None = None
    cidade: str | None = None
    moeda: str | None = None
    fuso_horario: str | None = None
    activa: bool | None = None


class EmpresaSaida(EmpresaResumo):
    nif: str | None
    pais: str
    provincia: str | None
    cidade: str | None
    moeda: str
    fuso_horario: str
    activa: bool
    criado_em: datetime
    actualizado_em: datetime


class UtilizadorSaida(Saida):
    id: str
    nome: str
    email: str
    telefone: str | None
    activo: bool
    superadmin: bool
    ultimo_acesso: datetime | None
    criado_em: datetime


class SessaoSaida(Saida):
    access_token: str
    token_type: str = "bearer"
    utilizador: UtilizadorSaida
    empresas: list[EmpresaResumo]
    empresa_actual: EmpresaResumo | None = None


class PerfilSessao(BaseModel):
    utilizador: UtilizadorSaida
    empresas: list[EmpresaResumo]
    empresa_actual: EmpresaResumo | None
    papel: str | None
    permissoes: list[str]


class MembroSaida(Saida):
    id: str
    user_id: str
    nome: str
    email: str
    role_id: str
    role_codigo: str
    role_nome: str
    activo: bool
    criado_em: datetime


class UtilizadorCriar(Entrada):
    nome: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=160)
    senha: str = Field(min_length=8, max_length=200)
    telefone: str | None = None
    role_id: str
    activo: bool = True
    superadmin: bool = False


class UtilizadorActualizar(Entrada):
    nome: str | None = Field(None, min_length=2, max_length=160)
    telefone: str | None = None
    senha: str | None = Field(None, min_length=8, max_length=200)
    activo: bool | None = None


class MembroActualizar(Entrada):
    role_id: str | None = None
    activo: bool | None = None


class AlterarSenhaIn(Entrada):
    senha_actual: str
    senha_nova: str = Field(min_length=8, max_length=200)


class PermissaoSaida(Saida):
    id: str
    modulo: str
    accao: str
    descricao: str | None


class PerfilCriar(Entrada):
    codigo: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9_]+$")
    nome: str = Field(min_length=2, max_length=120)
    descricao: str | None = None
    permissoes: list[str] = Field(default_factory=list, description="Códigos modulo:accao")


class PerfilActualizar(Entrada):
    nome: str | None = Field(None, min_length=2, max_length=120)
    descricao: str | None = None
    permissoes: list[str] | None = None


class PerfilSaida(Saida):
    id: str
    codigo: str
    nome: str
    descricao: str | None
    sistema: bool
    permissoes: list[str] = Field(default_factory=list)
    membros: int = 0


# ---------------------------------------------------------------- projectos, áreas e litologias
class ProjectoCriar(Entrada):
    codigo: str | None = Field(None, max_length=60, description="Vazio = gerado automaticamente (PR-001, ...)")
    nome: str = Field(min_length=2, max_length=180)
    descricao: str | None = None
    mineral: str | None = None
    concessao: str | None = None
    pais: str = "Angola"
    provincia: str | None = None
    municipio: str | None = None
    area_km2: float | None = Field(None, ge=0)
    geometria: dict | None = Field(None, description="Geometria GeoJSON da área do projecto")
    sistema_coordenadas: str | None = Field(None, max_length=40)
    estado: EstadoProjecto = "planeado"
    data_inicio: date | None = None
    data_fim: date | None = None
    gestor_id: str | None = None
    # FX-P-02 a FX-P-04
    titular: str | None = Field(None, max_length=160)
    titulo_numero: str | None = Field(None, max_length=80)
    titulo_validade: date | None = None
    titulo_entidade: str | None = Field(None, max_length=120, description="Entidade emissora (ex.: ANRM)")
    geologo_id: str | None = None
    orcamento_usd: float | None = Field(None, ge=0)
    metros_planeados: float | None = Field(None, ge=0)

    @model_validator(mode="after")
    def _datas(self):
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            raise ValueError("data_fim não pode ser anterior a data_inicio")
        return self


class ProjectoActualizar(Entrada):
    codigo: str | None = Field(None, min_length=1, max_length=60)
    nome: str | None = Field(None, min_length=2, max_length=180)
    descricao: str | None = None
    mineral: str | None = None
    concessao: str | None = None
    pais: str | None = None
    provincia: str | None = None
    municipio: str | None = None
    area_km2: float | None = Field(None, ge=0)
    geometria: dict | None = None
    sistema_coordenadas: str | None = Field(None, max_length=40)
    estado: EstadoProjecto | None = None
    data_inicio: date | None = None
    data_fim: date | None = None
    gestor_id: str | None = None
    titular: str | None = Field(None, max_length=160)
    titulo_numero: str | None = Field(None, max_length=80)
    titulo_validade: date | None = None
    titulo_entidade: str | None = Field(None, max_length=120)
    geologo_id: str | None = None
    orcamento_usd: float | None = Field(None, ge=0)
    metros_planeados: float | None = Field(None, ge=0)


class ProjectoSaida(Saida):
    id: str
    company_id: str
    codigo: str
    nome: str
    descricao: str | None
    mineral: str | None
    concessao: str | None
    pais: str
    provincia: str | None
    municipio: str | None
    area_km2: float | None
    geometria: dict | None
    sistema_coordenadas: str | None = None
    tipo_commodity: str | None = None
    estado: str
    data_inicio: date | None
    data_fim: date | None
    gestor_id: str | None
    metodologia: str | None = None
    metodologia_secundaria: str | None = None
    grupo_complexidade: str | None = None
    fase_codigo: str | None = None
    titular: str | None = None
    titulo_numero: str | None = None
    titulo_validade: date | None = None
    titulo_entidade: str | None = None
    titulo_alerta: str | None = None
    geologo_id: str | None = None
    orcamento_usd: float | None = None
    metros_planeados: float | None = None
    criado_em: datetime
    actualizado_em: datetime
    eliminado_em: datetime | None


class MetodologiaActualizar(Entrada):
    """F5-07 a F5-10, F5-15: configuração da metodologia do projecto."""
    metodologia: str | None = Field(None, max_length=20)
    metodologia_secundaria: str | None = Field(None, max_length=20)
    grupo_complexidade: str | None = Field(None, max_length=4)
    edicao_codigo: str | None = Field(None, max_length=40)
    pessoa_competente: dict | None = None
    condicionantes: dict | None = None


class MudarFase(Entrada):
    """F5-12: passar o projecto para outra fase."""
    fase_codigo: str = Field(min_length=1, max_length=40)
    justificacao: str | None = None


class EntregavelActualizar(Entrada):
    estado: str = Field(pattern="^(pendente|fechado|justificado)$")
    justificacao: str | None = None


class Table1Guardar(Entrada):
    norma: str = Field(pattern="^(JORC|SAMREC)$")
    criterios: dict[str, dict]


class AreaProjetoCriar(Entrada):
    nome: str = Field(min_length=2, max_length=120)
    descricao: str | None = None
    area_km2: float | None = Field(None, ge=0)
    geometria: dict | None = None


class AreaProjectoActualizar(Entrada):
    nome: str | None = Field(None, min_length=2, max_length=120)
    descricao: str | None = None
    area_km2: float | None = Field(None, ge=0)
    geometria: dict | None = None


class AreaProjectoSaida(Saida):
    id: str
    company_id: str
    project_id: str
    nome: str
    descricao: str | None
    area_km2: float | None
    geometria: dict | None
    criado_em: datetime
    actualizado_em: datetime


class LitologiaCriar(Entrada):
    codigo: str = Field(min_length=1, max_length=40)
    nome: str = Field(min_length=2, max_length=120)
    descricao: str | None = None
    cor: str | None = None
    activo: bool = True


class LitologiaActualizar(Entrada):
    codigo: str | None = Field(None, min_length=1, max_length=40)
    nome: str | None = Field(None, min_length=2, max_length=120)
    descricao: str | None = None
    cor: str | None = None
    activo: bool | None = None


class LitologiaSaida(Saida):
    id: str
    company_id: str
    codigo: str
    nome: str
    descricao: str | None
    cor: str | None
    activo: bool
    criado_em: datetime
    actualizado_em: datetime


# ---------------------------------------------------------------- sondagens
class FuroCriar(Entrada):
    project_id: str
    codigo: str | None = Field(None, max_length=60, description="Vazio = gerado automaticamente (FUR-001, ...)")
    nome: str | None = None
    tipo: TipoFuro = "diamantado"
    estado: EstadoFuro = "planeado"
    x: float | None = None
    y: float | None = None
    z: float | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    azimute: float | None = Field(None, ge=0, le=360)
    inclinacao: float | None = Field(None, ge=-90, le=90)
    profundidade_prevista: float | None = Field(None, ge=0)
    profundidade_final: float | None = Field(None, ge=0)
    data_inicio: date | None = None
    data_fim: date | None = None
    sonda: str | None = None
    geologo_id: str | None = None
    notas: str | None = None
    sistema_coordenadas: str | None = Field(None, max_length=40, description="Código do catálogo (F3-02)")
    metodo_levantamento: str | None = Field(None, max_length=30, description="GPS, DGPS ou Estação total")
    target_id: str | None = Field(None, description="Alvo / anomalia que o furo testa (F3-05)")
    diametro: str | None = Field(None, max_length=20, description="HQ, NQ, PQ… ou mm (RC/percussão) — FX-S-01")
    empreiteiro: str | None = Field(None, max_length=120, description="Código do catálogo de empreiteiros")
    motivo_abandono: str | None = None
    custo_usd: float | None = Field(None, ge=0, description="Custo do furo (relatório mensal, F6-02)")

    @model_validator(mode="after")
    def _validar(self):
        # dados mínimos de um furo: posição do colar, cota, orientação e profundidade prevista
        falta = []
        if not ((self.x is not None and self.y is not None)
                or (self.latitude is not None and self.longitude is not None)):
            falta.append("coordenadas do colar (X/Y ou latitude/longitude)")
        for campo, rotulo in (("z", "cota Z"), ("azimute", "azimute"), ("inclinacao", "inclinação"),
                              ("profundidade_prevista", "profundidade prevista")):
            if getattr(self, campo) is None:
                falta.append(rotulo)
        if falta:
            raise ValueError("Faltam dados obrigatórios do furo: " + ", ".join(falta))
        # F1-07: profundidade final acima da prevista é aviso (furo aprofundado), não erro
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            raise ValueError("data_fim não pode ser anterior a data_inicio")
        if self.data_fim and self.data_fim > date.today():
            raise ValueError("data_fim não pode ser uma data futura (marca a conclusão do furo)")
        return self


class FuroActualizar(Entrada):
    codigo: str | None = Field(None, min_length=1, max_length=60)
    nome: str | None = None
    tipo: TipoFuro | None = None
    estado: EstadoFuro | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    azimute: float | None = Field(None, ge=0, le=360)
    inclinacao: float | None = Field(None, ge=-90, le=90)
    profundidade_prevista: float | None = Field(None, ge=0)
    profundidade_final: float | None = Field(None, ge=0)
    data_inicio: date | None = None
    data_fim: date | None = None
    sonda: str | None = None
    geologo_id: str | None = None
    notas: str | None = None
    sistema_coordenadas: str | None = Field(None, max_length=40)
    metodo_levantamento: str | None = Field(None, max_length=30)
    target_id: str | None = None
    diametro: str | None = Field(None, max_length=20)
    empreiteiro: str | None = Field(None, max_length=120)
    motivo_abandono: str | None = None
    custo_usd: float | None = Field(None, ge=0)


class FuroSaida(Saida):
    id: str
    company_id: str
    project_id: str
    codigo: str
    nome: str | None
    tipo: str
    estado: str
    x: float | None
    y: float | None
    z: float | None
    latitude: float | None
    longitude: float | None
    azimute: float | None
    inclinacao: float | None
    profundidade_prevista: float | None
    profundidade_final: float | None
    data_inicio: date | None
    data_fim: date | None
    sonda: str | None
    geologo_id: str | None
    notas: str | None
    criado_em: datetime
    actualizado_em: datetime
    eliminado_em: datetime | None
    sistema_coordenadas: str | None = None
    metodo_levantamento: str | None = None
    target_id: str | None = None
    diametro: str | None = None
    empreiteiro: str | None = None
    motivo_abandono: str | None = None
    custo_usd: float | None = None
    avisos: list[str] = Field(default_factory=list)


class FuroDetalhe(FuroSaida):
    projecto_codigo: str | None = None
    projecto_nome: str | None = None
    alvo_codigo: str | None = None
    num_surveys: int = 0
    num_intervalos: int = 0
    num_amostras: int = 0
    # FX-I-04: calculados a partir do logging dos intervalos
    espessura_cobertura: float | None = None
    topo_kimberlito: float | None = None


class SurveyCriar(Entrada):
    profundidade: float = Field(ge=0)
    azimute: float = Field(ge=0, le=360)
    inclinacao: float = Field(ge=-90, le=90)
    metodo: str | None = None


class SurveySaida(Saida):
    id: str
    company_id: str
    drill_hole_id: str
    profundidade: float
    azimute: float
    inclinacao: float
    metodo: str | None
    criado_em: datetime


class IntervaloCriar(Entrada):
    de: float = Field(ge=0)
    ate: float = Field(gt=0)
    lithology_id: str | None = None
    alteracao: str | None = None
    descricao: str | None = None
    recuperacao_pct: float | None = Field(None, ge=0, le=100)
    rqd_pct: float | None = Field(None, ge=0, le=100)
    zona_mineralizada: bool | None = None
    dominio: str | None = Field(None, max_length=120)
    cor: str | None = Field(None, max_length=60)
    granulometria: str | None = Field(None, max_length=60)
    grau_alteracao: GrauAlteracao | None = None
    xenolitos_pct: float | None = Field(None, ge=0, le=100)
    xenolitos_tipo: str | None = Field(None, max_length=160)
    indicadores_visiveis: bool | None = None
    indicadores_quais: str | None = Field(None, max_length=160)
    contacto: ContactoIntervalo | None = None

    @model_validator(mode="after")
    def _ordem(self):
        if self.ate <= self.de:
            raise ValueError("ate tem de ser maior do que de")
        return self


class IntervaloActualizar(Entrada):
    de: float | None = Field(None, ge=0)
    ate: float | None = Field(None, gt=0)
    lithology_id: str | None = None
    alteracao: str | None = None
    descricao: str | None = None
    recuperacao_pct: float | None = Field(None, ge=0, le=100)
    rqd_pct: float | None = Field(None, ge=0, le=100)
    zona_mineralizada: bool | None = None
    dominio: str | None = Field(None, max_length=120)
    cor: str | None = Field(None, max_length=60)
    granulometria: str | None = Field(None, max_length=60)
    grau_alteracao: GrauAlteracao | None = None
    xenolitos_pct: float | None = Field(None, ge=0, le=100)
    xenolitos_tipo: str | None = Field(None, max_length=160)
    indicadores_visiveis: bool | None = None
    indicadores_quais: str | None = Field(None, max_length=160)
    contacto: ContactoIntervalo | None = None


class IntervaloSaida(Saida):
    id: str
    company_id: str
    drill_hole_id: str
    de: float
    ate: float
    lithology_id: str | None
    alteracao: str | None
    descricao: str | None
    recuperacao_pct: float | None
    rqd_pct: float | None
    zona_mineralizada: bool | None = None
    dominio: str | None = None
    cor: str | None = None
    granulometria: str | None = None
    grau_alteracao: str | None = None
    xenolitos_pct: float | None = None
    xenolitos_tipo: str | None = None
    indicadores_visiveis: bool | None = None
    indicadores_quais: str | None = None
    contacto: str | None = None
    criado_em: datetime
    actualizado_em: datetime


class PontoTrajectoria(BaseModel):
    profundidade: float
    x: float
    y: float
    z: float


class TrajectoriaSaida(BaseModel):
    drill_hole_id: str
    collar: PontoTrajectoria | None
    comprimento: float
    pontos: list[PontoTrajectoria]


# ---------------------------------------------------------------- amostras, laboratórios e análises
class AmostraCriar(Entrada):
    project_id: str
    drill_hole_id: str | None = None
    drill_interval_id: str | None = None
    codigo: str = Field(min_length=1, max_length=60)
    tipo: TipoAmostra = "testemunho"
    de: float | None = Field(None, ge=0)
    ate: float | None = Field(None, ge=0)
    peso_kg: float | None = Field(None, ge=0)
    estado: EstadoAmostra = "registada"
    data_recolha: date | None = None
    recolhido_por: str | None = None
    notas: str | None = None
    target_id: str | None = Field(None, description="Alvo (amostras de superfície; nas de furo vem do furo)")
    qaqc_tipo: QaqcTipo = "normal"
    crm_id: str | None = None
    amostra_original_id: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    x: float | None = None
    y: float | None = None
    sistema_coordenadas: str | None = Field(None, max_length=40)
    volume_m3: float | None = Field(None, ge=0)
    massa_humida_kg: float | None = Field(None, ge=0)
    massa_seca_kg: float | None = Field(None, ge=0)
    fracao_mm: str | None = Field(None, max_length=40)
    destino: DestinoAmostra | None = None
    laboratory_id: str | None = None
    lote: str | None = Field(None, max_length=80)
    data_envio: date | None = None
    data_recepcao: date | None = None
    custodia: Custodia | None = None

    @model_validator(mode="after")
    def _intervalo(self):
        if self.de is not None and self.ate is not None and self.ate <= self.de:
            raise ValueError("ate tem de ser maior do que de")
        return self


class AmostraActualizar(Entrada):
    drill_hole_id: str | None = None
    drill_interval_id: str | None = None
    codigo: str | None = Field(None, min_length=1, max_length=60)
    tipo: TipoAmostra | None = None
    de: float | None = Field(None, ge=0)
    ate: float | None = Field(None, ge=0)
    peso_kg: float | None = Field(None, ge=0)
    estado: EstadoAmostra | None = None
    data_recolha: date | None = None
    recolhido_por: str | None = None
    notas: str | None = None
    target_id: str | None = None
    qaqc_tipo: QaqcTipo | None = None
    crm_id: str | None = None
    amostra_original_id: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    x: float | None = None
    y: float | None = None
    sistema_coordenadas: str | None = Field(None, max_length=40)
    volume_m3: float | None = Field(None, ge=0)
    massa_humida_kg: float | None = Field(None, ge=0)
    massa_seca_kg: float | None = Field(None, ge=0)
    fracao_mm: str | None = Field(None, max_length=40)
    destino: DestinoAmostra | None = None
    laboratory_id: str | None = None
    lote: str | None = Field(None, max_length=80)
    data_envio: date | None = None
    data_recepcao: date | None = None
    custodia: Custodia | None = None


class AmostraSaida(Saida):
    id: str
    company_id: str
    project_id: str
    drill_hole_id: str | None
    drill_interval_id: str | None
    codigo: str
    tipo: str
    de: float | None
    ate: float | None
    peso_kg: float | None
    estado: str
    data_recolha: date | None
    recolhido_por: str | None
    notas: str | None
    target_id: str | None = None
    qaqc_tipo: str = "normal"
    crm_id: str | None = None
    amostra_original_id: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    x: float | None = None
    y: float | None = None
    sistema_coordenadas: str | None = None
    volume_m3: float | None = None
    massa_humida_kg: float | None = None
    massa_seca_kg: float | None = None
    densidade_aparente: float | None = None
    humidade_pct: float | None = None
    fracao_mm: str | None = None
    destino: str | None = None
    laboratory_id: str | None = None
    lote: str | None = None
    data_envio: date | None = None
    data_recepcao: date | None = None
    custodia: dict | None = None
    avisos: list[str] = Field(default_factory=list)
    criado_em: datetime
    actualizado_em: datetime
    eliminado_em: datetime | None


class LaboratorioCriar(Entrada):
    codigo: str = Field(min_length=1, max_length=40)
    nome: str = Field(min_length=2, max_length=160)
    contacto: str | None = None
    email: str | None = None
    telefone: str | None = None
    pais: str | None = None
    acreditacao: str | None = None
    activo: bool = True


class LaboratorioActualizar(Entrada):
    codigo: str | None = Field(None, min_length=1, max_length=40)
    nome: str | None = Field(None, min_length=2, max_length=160)
    contacto: str | None = None
    email: str | None = None
    telefone: str | None = None
    pais: str | None = None
    acreditacao: str | None = None
    activo: bool | None = None


class LaboratorioSaida(Saida):
    id: str
    company_id: str
    codigo: str
    nome: str
    contacto: str | None
    email: str | None
    telefone: str | None
    pais: str | None
    acreditacao: str | None
    activo: bool
    criado_em: datetime
    actualizado_em: datetime


class ResultadoCriar(Entrada):
    sample_id: str
    laboratory_id: str
    parametro: str = Field(min_length=1, max_length=40)
    valor: float | None = Field(None, ge=0, description="Vazio com abaixo_ld = «<LD»")
    # F2-16: vazio = unidade do catálogo de parâmetros
    unidade: str | None = Field(default=None, min_length=1, max_length=20)
    metodo: str | None = None
    limite_deteccao: float | None = Field(None, ge=0)
    abaixo_ld: bool = Field(False, description="F4-10: resultado abaixo do limite de detecção")
    data_resultado: date | None = None
    estado: EstadoResultado = "preliminar"

    @model_validator(mode="after")
    def _valor(self):
        if self.valor is None and not self.abaixo_ld:
            raise ValueError("Indique o valor (ou marque «abaixo do limite de detecção»)")
        return self


class ResultadoActualizar(Entrada):
    parametro: str | None = Field(None, min_length=1, max_length=40)
    valor: float | None = Field(None, ge=0)
    unidade: str | None = Field(None, min_length=1, max_length=20)
    metodo: str | None = None
    limite_deteccao: float | None = Field(None, ge=0)
    abaixo_ld: bool | None = None
    data_resultado: date | None = None
    estado: EstadoResultado | None = None


class ResultadoSaida(Saida):
    id: str
    company_id: str
    sample_id: str
    laboratory_id: str
    parametro: str
    valor: float
    unidade: str
    metodo: str | None
    limite_deteccao: float | None
    abaixo_ld: bool = False
    data_resultado: date | None
    estado: str
    validado_por: str | None
    validado_em: datetime | None
    criado_em: datetime
    actualizado_em: datetime


# ---------------------------------------------------------------- modelação 3D
class ModeloCriar(Entrada):
    project_id: str
    nome: str = Field(min_length=2, max_length=160)
    descricao: str | None = None
    tipo: TipoModelo = "combinado"
    estado: EstadoModelo = "rascunho"


class ModeloActualizar(Entrada):
    nome: str | None = Field(None, min_length=2, max_length=160)
    descricao: str | None = None
    tipo: TipoModelo | None = None
    estado: EstadoModelo | None = None


class ModeloSaida(Saida):
    id: str
    company_id: str
    project_id: str
    nome: str
    descricao: str | None
    tipo: str
    estado: str
    versao_actual: int
    criado_por: str | None
    criado_em: datetime
    actualizado_em: datetime
    eliminado_em: datetime | None


class DominioCriar(Entrada):
    codigo: str = Field(min_length=1, max_length=40)
    nome: str = Field(min_length=2, max_length=120)
    descricao: str | None = None
    cor: str | None = None
    lithology_id: str | None = None
    volume_m3: float | None = Field(None, ge=0)


class DominioActualizar(Entrada):
    codigo: str | None = Field(None, min_length=1, max_length=40)
    nome: str | None = Field(None, min_length=2, max_length=120)
    descricao: str | None = None
    cor: str | None = None
    lithology_id: str | None = None
    volume_m3: float | None = Field(None, ge=0)


class DominioSaida(Saida):
    id: str
    company_id: str
    model_id: str
    codigo: str
    nome: str
    descricao: str | None
    cor: str | None
    lithology_id: str | None
    volume_m3: float | None = None
    volume_solido_m3: float | None = None  # soma dos sólidos fechados ligados ao domínio (F6-14)
    validado_por: str | None = None
    validado_por_nome: str | None = None
    validado_em: datetime | None = None
    criado_em: datetime
    actualizado_em: datetime


class VersaoCriar(Entrada):
    numero_versao: int | None = Field(None, ge=1)
    nome: str | None = None
    descricao: str | None = None
    estado: EstadoModelo = "rascunho"
    ficheiro_chave: str | None = None
    ficheiro_url: str | None = None
    formato: FormatoModelo | None = None
    software_origem: SoftwareModelo | None = None
    metadados: dict | None = None


class VersaoSaida(Saida):
    id: str
    company_id: str
    model_id: str
    numero_versao: int
    nome: str | None
    descricao: str | None
    estado: str
    ficheiro_chave: str | None
    ficheiro_url: str | None
    formato: str | None
    software_origem: str | None = None
    metadados: dict | None
    criado_por: str | None
    validado_por: str | None
    validado_em: datetime | None
    criado_em: datetime
    actualizado_em: datetime


# ---------------------------------------------------------------- recursos
class EstimativaCriar(Entrada):
    project_id: str
    model_id: str | None = None
    nome: str = Field(min_length=2, max_length=160)
    metodo: MetodoEstimativa = "idw"
    commodity: str = Field(min_length=1, max_length=40)
    teor_corte: float | None = Field(None, ge=0, description="Só define o que entra na estimativa")
    teor_medio: float | None = Field(None, ge=0, description="Usado no cálculo do metal contido")
    unidade_teor: str = Field(default="ppm", min_length=1, max_length=20)
    densidade: float | None = Field(None, gt=0)
    estado: EstadoEstimativa = "rascunho"
    volume_m3: float | None = Field(None, ge=0)
    tonelagem: float | None = Field(None, ge=0)
    metal_contido: float | None = Field(None, ge=0)
    parametros: dict | None = None
    versao: int = Field(1, ge=1)
    # Fase 5 — classificação (F5-01, F5-02, F5-08, F5-14) e diamantes (F5-03, F5-05)
    dominio: str | None = Field(None, max_length=120)
    target_id: str | None = None
    data_referencia: date | None = None
    metodologia: str | None = Field(None, max_length=20)
    edicao_codigo: str | None = Field(None, max_length=40)
    categoria: str | None = Field(None, max_length=40)
    metodologia_secundaria: str | None = Field(None, max_length=20)
    categoria_secundaria: str | None = Field(None, max_length=40)
    classificacao_justificacao: str | None = None
    pessoa_competente: dict | None = None
    corte_inferior_mm: float | None = Field(None, gt=0)
    valor_usd_ct: float | None = Field(None, ge=0)
    criterios: dict | None = None


class EstimativaActualizar(Entrada):
    model_id: str | None = None
    nome: str | None = Field(None, min_length=2, max_length=160)
    metodo: MetodoEstimativa | None = None
    commodity: str | None = Field(None, min_length=1, max_length=40)
    teor_corte: float | None = Field(None, ge=0)
    teor_medio: float | None = Field(None, ge=0)
    unidade_teor: str | None = Field(None, min_length=1, max_length=20)
    densidade: float | None = Field(None, gt=0)
    estado: EstadoEstimativa | None = None
    volume_m3: float | None = Field(None, ge=0)
    tonelagem: float | None = Field(None, ge=0)
    metal_contido: float | None = Field(None, ge=0)
    parametros: dict | None = None
    versao: int | None = Field(None, ge=1)
    # Fase 5 — classificação (F5-01, F5-02, F5-08, F5-14) e diamantes (F5-03, F5-05)
    dominio: str | None = Field(None, max_length=120)
    target_id: str | None = None
    data_referencia: date | None = None
    metodologia: str | None = Field(None, max_length=20)
    edicao_codigo: str | None = Field(None, max_length=40)
    categoria: str | None = Field(None, max_length=40)
    metodologia_secundaria: str | None = Field(None, max_length=20)
    categoria_secundaria: str | None = Field(None, max_length=40)
    classificacao_justificacao: str | None = None
    pessoa_competente: dict | None = None
    corte_inferior_mm: float | None = Field(None, gt=0)
    valor_usd_ct: float | None = Field(None, ge=0)
    criterios: dict | None = None


class EstimativaSaida(Saida):
    id: str
    company_id: str
    project_id: str
    model_id: str | None
    nome: str
    metodo: str
    commodity: str
    teor_corte: float | None
    teor_medio: float | None = None
    unidade_teor: str
    densidade: float | None
    estado: str
    volume_m3: float | None
    tonelagem: float | None
    metal_contido: float | None
    unidade_metal: str | None = None
    avisos: list[str] = Field(default_factory=list)
    parametros: dict | None
    versao: int
    dominio: str | None = None
    target_id: str | None = None
    data_referencia: date | None = None
    metodologia: str | None = None
    edicao_codigo: str | None = None
    categoria: str | None = None
    metodologia_secundaria: str | None = None
    categoria_secundaria: str | None = None
    classificacao_por: str | None = None
    classificacao_em: datetime | None = None
    classificacao_justificacao: str | None = None
    pessoa_competente: dict | None = None
    corte_inferior_mm: float | None = None
    valor_usd_ct: float | None = None
    quilates: float | None = None
    valor_usd_t: float | None = None
    valor_usd_total: float | None = None
    criterios: dict | None = None
    criado_por: str | None
    validado_por: str | None
    validado_em: datetime | None
    criado_em: datetime
    actualizado_em: datetime


# ---------------------------------------------------------------- auditoria, dashboard e importação
class AuditoriaSaida(Saida):
    id: str
    company_id: str | None
    user_id: str | None
    accao: str
    entidade: str
    entidade_id: str | None
    dados_antes: dict | None
    dados_depois: dict | None
    ip: str | None
    criado_em: datetime
    user_nome: str | None = None
    user_email: str | None = None
    entidade_codigo: str | None = None


class MetalCommodity(BaseModel):
    commodity: str
    unidade: str
    valor: float
    validado: float


class DashboardSaida(BaseModel):
    projectos_activos: int
    area_explorada_km2: float
    sondagens: int
    sondagens_concluidas: int = 0
    metros_perfurados: float
    amostras: int
    amostras_analisadas: int = 0
    por_estado_amostra: dict[str, int] = Field(default_factory=dict)
    resultados_laboratoriais: int
    resultados_validados: int
    modelos_geologicos: int
    modelos_validados: int = 0
    estimativas: int
    estimativas_validadas: int = 0
    tonelagem_total: float
    tonelagem_validada: float = 0.0
    metal_contido_total: float
    metal_por_commodity: list[MetalCommodity] = Field(default_factory=list)
    por_estado_sondagem: dict[str, int]
    por_estado_alvo: dict[str, int] = Field(default_factory=dict)
    funil_alvos: dict[str, int] = Field(default_factory=dict)
    recursos_por_categoria: list[dict] = Field(default_factory=list)
    por_mineral: list[dict]
    # FX-D-02 / FX-D-03
    metros_mes: float = 0.0
    metros_planeados_mes: float = 0.0
    furos_em_curso: int = 0
    amostras_pendentes_lab: int = 0
    turnaround_medio_dias: float | None = None
    turnaround_max_dias: int | None = None
    lotes_qaqc_decididos: int = 0
    taxa_falhas_qaqc_pct: float | None = None
    metros_por_mes: list[dict] = Field(default_factory=list)
    metros_por_sonda: list[dict] = Field(default_factory=list)
    # FX-D-05 a FX-D-07
    diamantes: dict = Field(default_factory=dict)
    # FX-P-04 (só com project_id)
    plano_execucao: dict | None = None


class ErroImportacao(BaseModel):
    linha: int
    mensagem: str


class ImportacaoSaida(BaseModel):
    validos: int
    criados: int
    ignorados: int
    previa: list[dict] = Field(default_factory=list)
    erros: list[ErroImportacao] = Field(default_factory=list)
    registo_id: str | None = None  # F6-12: registo da importação (com relatório de erros)


class RegistoImportacaoSaida(Saida):
    """F6-12: importação feita (ou recusada por erros)."""
    id: str
    entidade: str
    ficheiro: str
    estado: str
    linhas: int
    criados: int
    num_erros: int = 0
    user_id: str | None
    utilizador_nome: str | None = None
    criado_em: datetime


class MalhaSaida(Saida):
    """F6-14: sólido/superfície do modelo (sem os vértices, que vêm na cena)."""
    id: str
    model_id: str
    version_id: str
    domain_id: str | None
    nome: str
    tipo: str
    ficheiro: str | None
    formato: str | None
    volume_m3: float | None
    cor: str | None
    num_vertices: int = 0
    num_triangulos: int = 0
    criado_em: datetime
