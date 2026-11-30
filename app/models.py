"""Modelo de dados do MVP (20 tabelas), multiempresa.

Regras transversais:
- chaves primárias UUID guardadas como texto (compatível com SQLite e PostgreSQL);
- `company_id` em todos os dados de negócio, com índice, para isolamento entre clientes;
- chaves estrangeiras explícitas e `ON DELETE` definido;
- soft delete (`eliminado_em`) nas entidades críticas;
- datas em UTC e JSON para metadados/geometrias (GeoJSON).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

DIAS_ALERTA_TITULO = 90  # FX-P-02


def novo_id() -> str:
    return str(uuid.uuid4())


def agora() -> datetime:
    return datetime.now(timezone.utc)


class CriacaoMixin:
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, nullable=False)
    actualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=agora, onupdate=agora, nullable=False,
    )


class EliminacaoMixin:
    eliminado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------- 1-6. empresas, utilizadores e permissões
class Company(CriacaoMixin, Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    nif: Mapped[str | None] = mapped_column(String(40))
    pais: Mapped[str] = mapped_column(String(80), default="Angola", nullable=False)
    provincia: Mapped[str | None] = mapped_column(String(80))
    cidade: Mapped[str | None] = mapped_column(String(80))
    moeda: Mapped[str] = mapped_column(String(8), default="AOA", nullable=False)
    fuso_horario: Mapped[str] = mapped_column(String(60), default="Africa/Luanda", nullable=False)
    activa: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    eliminado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class User(CriacaoMixin, Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    telefone: Mapped[str | None] = mapped_column(String(40))
    activo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    superadmin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ultimo_acesso: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(CriacaoMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("company_id", "codigo", name="uq_roles_company_codigo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(60), nullable=False)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    sistema: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("modulo", "accao", name="uq_permissions_modulo_accao"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    modulo: Mapped[str] = mapped_column(String(60), nullable=False)
    accao: Mapped[str] = mapped_column(String(40), nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(200))


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[str] = mapped_column(String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True,
    )


class CompanyUser(CriacaoMixin, Base):
    __tablename__ = "company_users"
    __table_args__ = (
        UniqueConstraint("company_id", "user_id", name="uq_company_users_company_user"),
        Index("ix_company_users_company", "company_id"),
        Index("ix_company_users_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_id: Mapped[str] = mapped_column(String(36), ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# ---------------------------------------------------------------- 7-9. projectos e litologias
class Project(CriacaoMixin, EliminacaoMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("company_id", "codigo", name="uq_projects_company_codigo"),
        Index("ix_projects_company_estado", "company_id", "estado"),
        Index("ix_projects_company_nome", "company_id", "nome"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(60), nullable=False)
    nome: Mapped[str] = mapped_column(String(180), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    mineral: Mapped[str | None] = mapped_column(String(80))
    concessao: Mapped[str | None] = mapped_column(String(120))
    pais: Mapped[str] = mapped_column(String(80), default="Angola", nullable=False)
    provincia: Mapped[str | None] = mapped_column(String(80))
    municipio: Mapped[str | None] = mapped_column(String(80))
    area_km2: Mapped[float | None] = mapped_column(Float)
    geometria: Mapped[dict | None] = mapped_column(JSON)
    # F3-01: sistema de coordenadas de origem do polígono (código do catálogo); a geometria fica em WGS84
    sistema_coordenadas: Mapped[str | None] = mapped_column(String(40))
    # F4-00: tipo de commodity do mineral principal (metálica, diamante, industrial), do catálogo
    tipo_commodity: Mapped[str | None] = mapped_column(String(20))
    estado: Mapped[str] = mapped_column(String(30), default="planeado", nullable=False)
    data_inicio: Mapped[date | None] = mapped_column(Date)
    data_fim: Mapped[date | None] = mapped_column(Date)
    gestor_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    # Fase 5 (§5B.A/B): metodologia como camada escolhida por projecto
    metodologia: Mapped[str | None] = mapped_column(String(20))  # F5-07: GKZ, JORC, SAMREC, NI 43-101
    metodologia_secundaria: Mapped[str | None] = mapped_column(String(20))  # F5-08: dupla apresentação
    grupo_complexidade: Mapped[str | None] = mapped_column(String(4))  # F5-09: I a IV (russa)
    edicao_codigo: Mapped[str | None] = mapped_column(String(40))  # F5-10 / F2-13: código do catálogo
    pessoa_competente: Mapped[dict | None] = mapped_column(JSON)  # F5-10: nome, organismo, numero_membro
    fase_codigo: Mapped[str | None] = mapped_column(String(40))  # F5-13: fase actual (catálogo «fase»)
    entregaveis: Mapped[list | None] = mapped_column(JSON)  # F5-11: entregáveis da fase actual
    condicionantes: Mapped[dict | None] = mapped_column(JSON)  # F5-15: {código do catálogo: valor}
    # FX-P-02: título mineiro (titular, número, validade com alerta de expiração, entidade emissora)
    titular: Mapped[str | None] = mapped_column(String(160))
    titulo_numero: Mapped[str | None] = mapped_column(String(80))
    titulo_validade: Mapped[date | None] = mapped_column(Date)
    titulo_entidade: Mapped[str | None] = mapped_column(String(120))
    # FX-P-03: geólogo responsável (o gestor é gestor_id)
    geologo_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    # FX-P-04: orçamento e metros planeados (os executados vêm dos furos)
    orcamento_usd: Mapped[float | None] = mapped_column(Float)
    metros_planeados: Mapped[float | None] = mapped_column(Float)

    @property
    def titulo_alerta(self) -> str | None:
        """FX-P-02: alerta de expiração do título (expirado ou a menos de 90 dias)."""
        if self.titulo_validade is None:
            return None
        dias = (self.titulo_validade - date.today()).days
        if dias < 0:
            return f"Título expirado há {-dias} dia(s)"
        if dias <= DIAS_ALERTA_TITULO:
            return f"Título expira dentro de {dias} dia(s)"
        return None


class ProjectArea(CriacaoMixin, Base):
    __tablename__ = "project_areas"
    __table_args__ = (Index("ix_project_areas_company_project", "company_id", "project_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    area_km2: Mapped[float | None] = mapped_column(Float)
    geometria: Mapped[dict | None] = mapped_column(JSON)


class Target(CriacaoMixin, EliminacaoMixin, Base):
    """F3-03: Alvo / Corpo kimberlítico (§5A.A), ligado ao projecto."""
    __tablename__ = "targets"
    __table_args__ = (
        UniqueConstraint("company_id", "codigo", name="uq_targets_company_codigo"),
        Index("ix_targets_company_project", "company_id", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(60), nullable=False)
    nome: Mapped[str | None] = mapped_column(String(160))
    origem: Mapped[str] = mapped_column(String(40), nullable=False)
    sistema_coordenadas: Mapped[str | None] = mapped_column(String(40))
    centro_x: Mapped[float | None] = mapped_column(Float)
    centro_y: Mapped[float | None] = mapped_column(Float)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    contorno: Mapped[dict | None] = mapped_column(JSON)
    area_ha: Mapped[float | None] = mapped_column(Float)
    estado: Mapped[str] = mapped_column(String(30), default="anomalia", nullable=False)
    prioridade: Mapped[str] = mapped_column(String(10), default="media", nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)


class Lithology(CriacaoMixin, Base):
    __tablename__ = "lithologies"
    __table_args__ = (UniqueConstraint("company_id", "codigo", name="uq_lithologies_company_codigo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    cor: Mapped[str | None] = mapped_column(String(20))
    activo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# ---------------------------------------------------------------- 10-12. sondagens
class DrillHole(CriacaoMixin, EliminacaoMixin, Base):
    __tablename__ = "drill_holes"
    __table_args__ = (
        UniqueConstraint("project_id", "codigo", name="uq_drill_holes_project_codigo"),
        Index("ix_drill_holes_company_project", "company_id", "project_id"),
        Index("ix_drill_holes_company_estado", "company_id", "estado"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(60), nullable=False)
    nome: Mapped[str | None] = mapped_column(String(120))
    tipo: Mapped[str] = mapped_column(String(30), default="diamantado", nullable=False)
    estado: Mapped[str] = mapped_column(String(30), default="planeado", nullable=False)
    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    z: Mapped[float | None] = mapped_column(Float)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    azimute: Mapped[float | None] = mapped_column(Float)
    inclinacao: Mapped[float | None] = mapped_column(Float)
    profundidade_prevista: Mapped[float | None] = mapped_column(Float)
    profundidade_final: Mapped[float | None] = mapped_column(Float)
    data_inicio: Mapped[date | None] = mapped_column(Date)
    data_fim: Mapped[date | None] = mapped_column(Date)
    sonda: Mapped[str | None] = mapped_column(String(120))
    geologo_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    notas: Mapped[str | None] = mapped_column(Text)
    # F3-02: sistema de coordenadas do colar (código do catálogo) e método de levantamento
    sistema_coordenadas: Mapped[str | None] = mapped_column(String(40))
    metodo_levantamento: Mapped[str | None] = mapped_column(String(30))
    # F3-05: alvo / anomalia que o furo testa
    target_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("targets.id", ondelete="SET NULL"))
    # FX-S-01: diâmetro (HQ/NQ/PQ ou mm), empreiteiro (catálogo) separado da sonda
    diametro: Mapped[str | None] = mapped_column(String(20))
    empreiteiro: Mapped[str | None] = mapped_column(String(120))
    # FX-S-02: motivo de abandono
    motivo_abandono: Mapped[str | None] = mapped_column(Text)
    # F6-02: custo do furo (relatório mensal de sondagens)
    custo_usd: Mapped[float | None] = mapped_column(Float)

    @property
    def avisos(self) -> list[str]:
        """F1-07: aprofundar o furo além do previsto é normal — fica como aviso, não bloqueia."""
        if self.profundidade_final is not None and self.profundidade_prevista is not None \
                and self.profundidade_final > self.profundidade_prevista:
            excesso = round(self.profundidade_final - self.profundidade_prevista, 2)
            avisos = [f"Profundidade final excede a prevista em {excesso:g} m (furo aprofundado)"]
        else:
            avisos = []
        if self.estado == "abandonado" and not (self.motivo_abandono or "").strip():
            avisos.append("Furo abandonado sem motivo de abandono (FX-S-02)")
        return avisos


class DrillSurvey(CriacaoMixin, Base):
    __tablename__ = "drill_surveys"
    __table_args__ = (
        UniqueConstraint("drill_hole_id", "profundidade", name="uq_drill_surveys_hole_profundidade"),
        Index("ix_drill_surveys_company_hole", "company_id", "drill_hole_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    drill_hole_id: Mapped[str] = mapped_column(String(36), ForeignKey("drill_holes.id", ondelete="CASCADE"), nullable=False)
    profundidade: Mapped[float] = mapped_column(Float, nullable=False)
    azimute: Mapped[float] = mapped_column(Float, nullable=False)
    inclinacao: Mapped[float] = mapped_column(Float, nullable=False)
    metodo: Mapped[str | None] = mapped_column(String(60))


class DrillInterval(CriacaoMixin, Base):
    __tablename__ = "drill_intervals"
    __table_args__ = (Index("ix_drill_intervals_company_hole", "company_id", "drill_hole_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    drill_hole_id: Mapped[str] = mapped_column(String(36), ForeignKey("drill_holes.id", ondelete="CASCADE"), nullable=False)
    de: Mapped[float] = mapped_column(Float, nullable=False)
    ate: Mapped[float] = mapped_column(Float, nullable=False)
    lithology_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("lithologies.id", ondelete="SET NULL"))
    alteracao: Mapped[str | None] = mapped_column(String(120))
    descricao: Mapped[str | None] = mapped_column(Text)
    recuperacao_pct: Mapped[float | None] = mapped_column(Float)
    rqd_pct: Mapped[float | None] = mapped_column(Float)
    # FX-I-01: zona mineralizada é um campo próprio, não uma litologia
    zona_mineralizada: Mapped[bool | None] = mapped_column(Boolean)
    dominio: Mapped[str | None] = mapped_column(String(120))
    # FX-I-02 / FX-I-03
    cor: Mapped[str | None] = mapped_column(String(60))
    granulometria: Mapped[str | None] = mapped_column(String(60))
    grau_alteracao: Mapped[str | None] = mapped_column(String(20))
    xenolitos_pct: Mapped[float | None] = mapped_column(Float)
    xenolitos_tipo: Mapped[str | None] = mapped_column(String(160))
    indicadores_visiveis: Mapped[bool | None] = mapped_column(Boolean)
    indicadores_quais: Mapped[str | None] = mapped_column(String(160))
    contacto: Mapped[str | None] = mapped_column(String(30))  # topo_kimberlito, base_cobertura


# ---------------------------------------------------------------- 13-15. amostras, laboratórios e resultados
class Sample(CriacaoMixin, EliminacaoMixin, Base):
    __tablename__ = "samples"
    __table_args__ = (
        UniqueConstraint("company_id", "codigo", name="uq_samples_company_codigo"),
        Index("ix_samples_company_project", "company_id", "project_id"),
        Index("ix_samples_company_hole", "company_id", "drill_hole_id"),
        Index("ix_samples_company_estado", "company_id", "estado"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    drill_hole_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("drill_holes.id", ondelete="SET NULL"))
    drill_interval_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("drill_intervals.id", ondelete="SET NULL"))
    codigo: Mapped[str] = mapped_column(String(60), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), default="testemunho", nullable=False)
    de: Mapped[float | None] = mapped_column(Float)
    ate: Mapped[float | None] = mapped_column(Float)
    peso_kg: Mapped[float | None] = mapped_column(Float)
    estado: Mapped[str] = mapped_column(String(30), default="registada", nullable=False)
    data_recolha: Mapped[date | None] = mapped_column(Date)
    recolhido_por: Mapped[str | None] = mapped_column(String(120))
    notas: Mapped[str | None] = mapped_column(Text)
    # F3-04: alvo da amostra (amostras de superfície; nas de furo vem do furo)
    target_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("targets.id", ondelete="SET NULL"))
    # F4-01: tipo QA/QC; padrão aponta para o CRM do catálogo; duplicado aponta para a amostra original
    qaqc_tipo: Mapped[str] = mapped_column(String(20), default="normal", nullable=False)
    crm_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("catalog_items.id", ondelete="SET NULL"))
    amostra_original_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("samples.id", ondelete="SET NULL"))
    # F4-03: coordenadas das amostras de superfície
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    sistema_coordenadas: Mapped[str | None] = mapped_column(String(40))
    # F4-02 / F4-07: amostras volumétricas (bulk)
    volume_m3: Mapped[float | None] = mapped_column(Float)
    massa_humida_kg: Mapped[float | None] = mapped_column(Float)
    massa_seca_kg: Mapped[float | None] = mapped_column(Float)
    fracao_mm: Mapped[str | None] = mapped_column(String(40))
    # F4-04 / F4-07: rastreio do envio e cadeia de custódia
    destino: Mapped[str | None] = mapped_column(String(30))
    laboratory_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("laboratories.id", ondelete="SET NULL"))
    lote: Mapped[str | None] = mapped_column(String(80))
    data_envio: Mapped[date | None] = mapped_column(Date)
    data_recepcao: Mapped[date | None] = mapped_column(Date)
    custodia: Mapped[dict | None] = mapped_column(JSON)

    @property
    def densidade_aparente(self) -> float | None:
        """F4-07: t/m³ = massa seca ÷ volume."""
        if self.massa_seca_kg and self.volume_m3:
            return round(self.massa_seca_kg / 1000 / self.volume_m3, 3)
        return None

    @property
    def humidade_pct(self) -> float | None:
        """F4-07: % de água sobre a massa húmida."""
        if self.massa_humida_kg and self.massa_seca_kg is not None and self.massa_humida_kg > 0:
            return round((self.massa_humida_kg - self.massa_seca_kg) / self.massa_humida_kg * 100, 2)
        return None

    @property
    def avisos(self) -> list[str]:
        from sqlalchemy.orm import object_session

        from app.services.amostras import avisos_amostra
        return avisos_amostra(object_session(self), self)


class PlantProcessing(CriacaoMixin, Base):
    """F4-08: tratamento de uma amostra volumétrica na lavaria (§5A.D)."""
    __tablename__ = "plant_processing"
    __table_args__ = (Index("ix_plant_processing_company_sample", "company_id", "sample_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    sample_id: Mapped[str] = mapped_column(String(36), ForeignKey("samples.id", ondelete="CASCADE"), nullable=False)
    data_entrada: Mapped[date] = mapped_column(Date, nullable=False)
    data_tratamento: Mapped[date | None] = mapped_column(Date)
    massa_tratada_t: Mapped[float | None] = mapped_column(Float)
    corte_inferior_mm: Mapped[float | None] = mapped_column(Float)
    corte_superior_mm: Mapped[float | None] = mapped_column(Float)
    metodo_concentracao: Mapped[str | None] = mapped_column(String(20))
    massa_concentrado_kg: Mapped[float | None] = mapped_column(Float)
    responsavel_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    testemunhas: Mapped[list | None] = mapped_column(JSON)
    notas: Mapped[str | None] = mapped_column(Text)

    @property
    def rendimento_pct(self) -> float | None:
        """F4-08: massa de concentrado ÷ massa tratada."""
        if self.massa_concentrado_kg is not None and self.massa_tratada_t:
            return round(self.massa_concentrado_kg / (self.massa_tratada_t * 1000) * 100, 4)
        return None


class Laboratory(CriacaoMixin, Base):
    __tablename__ = "laboratories"
    __table_args__ = (UniqueConstraint("company_id", "codigo", name="uq_laboratories_company_codigo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    contacto: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(160))
    telefone: Mapped[str | None] = mapped_column(String(40))
    pais: Mapped[str | None] = mapped_column(String(80))
    acreditacao: Mapped[str | None] = mapped_column(String(120))
    activo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AssayResult(CriacaoMixin, Base):
    __tablename__ = "assay_results"
    __table_args__ = (
        UniqueConstraint("sample_id", "laboratory_id", "parametro", "metodo", name="uq_assay_results_sample_lab_param_metodo"),
        Index("ix_assay_results_company_sample", "company_id", "sample_id"),
        Index("ix_assay_results_company_parametro", "company_id", "parametro"),
        Index("ix_assay_results_company_estado", "company_id", "estado"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    sample_id: Mapped[str] = mapped_column(String(36), ForeignKey("samples.id", ondelete="CASCADE"), nullable=False)
    laboratory_id: Mapped[str] = mapped_column(String(36), ForeignKey("laboratories.id", ondelete="RESTRICT"), nullable=False)
    parametro: Mapped[str] = mapped_column(String(40), nullable=False)
    valor: Mapped[float] = mapped_column(Float, nullable=False)
    unidade: Mapped[str] = mapped_column(String(20), default="ppm", nullable=False)
    metodo: Mapped[str | None] = mapped_column(String(80))
    limite_deteccao: Mapped[float | None] = mapped_column(Float)
    # F4-10: valor abaixo do limite de detecção («<LD»); o valor guardado é o próprio LD
    abaixo_ld: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_resultado: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str] = mapped_column(String(30), default="preliminar", nullable=False)
    validado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QaqcBatch(CriacaoMixin, Base):
    """F4-11: decisão QA/QC por lote (aprovado / rejeitado), com quem decidiu e porquê."""
    __tablename__ = "qaqc_batches"
    __table_args__ = (UniqueConstraint("company_id", "project_id", "lote", name="uq_qaqc_batches_company_project_lote"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    lote: Mapped[str] = mapped_column(String(80), nullable=False)
    estado: Mapped[str] = mapped_column(String(20), default="pendente", nullable=False)
    comentario: Mapped[str | None] = mapped_column(Text)
    decidido_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DiamondResult(CriacaoMixin, Base):
    """F4-12: resultado de diamantes por amostra, depois do tratamento (§5A.E)."""
    __tablename__ = "diamond_results"
    __table_args__ = (Index("ix_diamond_results_company_sample", "company_id", "sample_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    sample_id: Mapped[str] = mapped_column(String(36), ForeignKey("samples.id", ondelete="CASCADE"), nullable=False)
    processing_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("plant_processing.id", ondelete="SET NULL"))
    numero_pedras: Mapped[int] = mapped_column(Integer, nullable=False)
    peso_total_ct: Mapped[float] = mapped_column(Float, nullable=False)
    maior_pedra_ct: Mapped[float | None] = mapped_column(Float)
    distribuicao: Mapped[dict | None] = mapped_column(JSON)  # {"+1": {"pedras": n, "ct": x}, ..., "+23": ...}
    qualidade: Mapped[dict | None] = mapped_column(JSON)  # {"gema_pct", "quase_gema_pct", "industrial_pct", "cor"}
    data_resultado: Mapped[date | None] = mapped_column(Date)
    notas: Mapped[str | None] = mapped_column(Text)


class IndicatorMineral(CriacaoMixin, Base):
    """F4-14: contagem e química de minerais indicadores por amostra e fracção (§5A.F)."""
    __tablename__ = "indicator_minerals"
    __table_args__ = (Index("ix_indicator_minerals_company_sample", "company_id", "sample_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    sample_id: Mapped[str] = mapped_column(String(36), ForeignKey("samples.id", ondelete="CASCADE"), nullable=False)
    mineral: Mapped[str] = mapped_column(String(40), nullable=False)
    fracao_mm: Mapped[str | None] = mapped_column(String(40))
    contagem_graos: Mapped[int] = mapped_column(Integer, nullable=False)
    massa_kg: Mapped[float | None] = mapped_column(Float)
    # química por microssonda, grão a grão: [{"grao": "1", "cr2o3": %, "cao": %, "mgo": %, "tio2": %}]
    analises: Mapped[list | None] = mapped_column(JSON)
    classificacao: Mapped[str | None] = mapped_column(String(20))  # manual (opcional)
    notas: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- 16-18. modelação geológica 3D
class GeologicalModel(CriacaoMixin, EliminacaoMixin, Base):
    __tablename__ = "geological_models"
    __table_args__ = (
        UniqueConstraint("project_id", "nome", name="uq_geological_models_project_nome"),
        Index("ix_geological_models_company_project", "company_id", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    tipo: Mapped[str] = mapped_column(String(30), default="combinado", nullable=False)
    estado: Mapped[str] = mapped_column(String(30), default="rascunho", nullable=False)
    versao_actual: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    criado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))


class GeologicalDomain(CriacaoMixin, Base):
    __tablename__ = "geological_domains"
    __table_args__ = (
        UniqueConstraint("model_id", "codigo", name="uq_geological_domains_model_codigo"),
        Index("ix_geological_domains_company_model", "company_id", "model_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[str] = mapped_column(String(36), ForeignKey("geological_models.id", ondelete="CASCADE"), nullable=False)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    cor: Mapped[str | None] = mapped_column(String(20))
    lithology_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("lithologies.id", ondelete="SET NULL"))
    # F6-16: volume por domínio e quem validou / quando
    volume_m3: Mapped[float | None] = mapped_column(Float)
    validado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelVersion(CriacaoMixin, Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("model_id", "numero_versao", name="uq_model_versions_model_numero"),
        Index("ix_model_versions_company_model", "company_id", "model_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[str] = mapped_column(String(36), ForeignKey("geological_models.id", ondelete="CASCADE"), nullable=False)
    numero_versao: Mapped[int] = mapped_column(Integer, nullable=False)
    nome: Mapped[str | None] = mapped_column(String(160))
    descricao: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[str] = mapped_column(String(30), default="rascunho", nullable=False)
    ficheiro_chave: Mapped[str | None] = mapped_column(String(255))
    ficheiro_url: Mapped[str | None] = mapped_column(String(500))
    formato: Mapped[str | None] = mapped_column(String(20))
    # F6-15: software de origem (Leapfrog, Micromine, Surpac, Datamine)
    software_origem: Mapped[str | None] = mapped_column(String(30))
    metadados: Mapped[dict | None] = mapped_column(JSON)
    criado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelMesh(CriacaoMixin, Base):
    """F6-14: sólido ou superfície de uma versão do modelo, para o visualizador 3D (sobre os furos).

    A malha vem de um ficheiro OBJ ou DXF (3DFACE) carregado na versão; fica guardada já lida
    (vértices nas coordenadas do projecto e faces em triângulos) para não depender de disco.
    """
    __tablename__ = "model_meshes"
    __table_args__ = (Index("ix_model_meshes_company_version", "company_id", "version_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[str] = mapped_column(String(36), ForeignKey("geological_models.id", ondelete="CASCADE"), nullable=False)
    version_id: Mapped[str] = mapped_column(String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False)
    domain_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("geological_domains.id", ondelete="SET NULL"))
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), default="solido", nullable=False)  # solido / superficie
    ficheiro: Mapped[str | None] = mapped_column(String(255))
    formato: Mapped[str | None] = mapped_column(String(10))
    vertices: Mapped[list] = mapped_column(JSON, nullable=False)  # [x, y, z, x, y, z, ...]
    faces: Mapped[list] = mapped_column(JSON, nullable=False)  # [i, j, k, ...] (triângulos)
    volume_m3: Mapped[float | None] = mapped_column(Float)  # só em sólidos fechados
    cor: Mapped[str | None] = mapped_column(String(20))


# ---------------------------------------------------------------- 19. estimativa de recursos
class ResourceEstimate(CriacaoMixin, Base):
    __tablename__ = "resource_estimates"
    __table_args__ = (
        Index("ix_resource_estimates_company_project", "company_id", "project_id"),
        Index("ix_resource_estimates_company_estado", "company_id", "estado"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("geological_models.id", ondelete="SET NULL"))
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    metodo: Mapped[str] = mapped_column(String(40), default="idw", nullable=False)
    commodity: Mapped[str] = mapped_column(String(40), nullable=False)
    teor_corte: Mapped[float | None] = mapped_column(Float)
    # F1-01: o metal contido usa o teor médio; o teor de corte só define o que entra na estimativa
    teor_medio: Mapped[float | None] = mapped_column(Float)
    unidade_teor: Mapped[str] = mapped_column(String(20), default="ppm", nullable=False)
    densidade: Mapped[float | None] = mapped_column(Float)
    estado: Mapped[str] = mapped_column(String(30), default="rascunho", nullable=False)
    volume_m3: Mapped[float | None] = mapped_column(Float)
    tonelagem: Mapped[float | None] = mapped_column(Float)
    metal_contido: Mapped[float | None] = mapped_column(Float)
    parametros: Mapped[dict | None] = mapped_column(JSON)
    versao: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    criado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Fase 5 — F5-01/F5-02: classificação, norma de reporte, domínio, data de referência, pessoa competente
    dominio: Mapped[str | None] = mapped_column(String(120))
    target_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("targets.id", ondelete="SET NULL"))
    data_referencia: Mapped[date | None] = mapped_column(Date)
    metodologia: Mapped[str | None] = mapped_column(String(20))
    edicao_codigo: Mapped[str | None] = mapped_column(String(40))
    categoria: Mapped[str | None] = mapped_column(String(40))
    metodologia_secundaria: Mapped[str | None] = mapped_column(String(20))
    categoria_secundaria: Mapped[str | None] = mapped_column(String(40))
    # F5-14: quem atribuiu a categoria, quando e com que justificação
    classificacao_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    classificacao_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    classificacao_justificacao: Mapped[str | None] = mapped_column(Text)
    pessoa_competente: Mapped[dict | None] = mapped_column(JSON)
    # F5-03 / F5-05: diamantes
    corte_inferior_mm: Mapped[float | None] = mapped_column(Float)
    valor_usd_ct: Mapped[float | None] = mapped_column(Float)
    # F5-16: critérios JORC/SAMREC; F5-18: avaliação da Table 1 ({norma: {critério: {estado, comentario}}})
    criterios: Mapped[dict | None] = mapped_column(JSON)
    table1: Mapped[dict | None] = mapped_column(JSON)

    @property
    def quilates(self) -> float | None:
        """F5-03: quilates contidos (o metal contido de uma estimativa em ct/100 t ou ct/t)."""
        return self.metal_contido if self.unidade_metal == "ct" else None

    @property
    def teor_ct_t(self) -> float | None:
        u = (self.unidade_teor or "").replace(" ", "").lower()
        if self.teor_medio is None:
            return None
        return self.teor_medio / 100 if u == "ct/100t" else self.teor_medio if u == "ct/t" else None

    @property
    def valor_usd_t(self) -> float | None:
        """F5-05: valor in situ por tonelada = ct/t × USD/ct."""
        ct_t = self.teor_ct_t
        return round(ct_t * self.valor_usd_ct, 4) if ct_t is not None and self.valor_usd_ct is not None else None

    @property
    def valor_usd_total(self) -> float | None:
        """F5-05: valor in situ total = quilates × USD/ct."""
        q = self.quilates
        return round(q * self.valor_usd_ct, 2) if q is not None and self.valor_usd_ct is not None else None

    @property
    def unidade_metal(self) -> str | None:
        """F1-03: unidade em que o metal contido está expresso (t, kg, oz, ct)."""
        from app.services.geo import unidade_metal
        return unidade_metal(self.unidade_teor)

    @property
    def avisos(self) -> list[str]:
        from app.services.geo import avisos_estimativa
        avisos = avisos_estimativa(self.densidade)
        if self.unidade_metal == "ct" and self.densidade and not 1.8 <= self.densidade <= 3.2:
            avisos.append(f"Densidade {self.densidade:g} t/m³ fora de 1,8–3,2 t/m³ (diamantes, F5-05)")
        if self.teor_medio is None and self.metal_contido:
            avisos.append("Metal contido calculado com o teor de corte (regra antiga). "
                          "Indique o teor médio para o recalcular.")
        return avisos


# ---------------------------------------------------------------- 20. auditoria
class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_company_criado", "company_id", "criado_em"),
        Index("ix_audit_logs_entidade", "entidade", "entidade_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("companies.id", ondelete="SET NULL"))
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    accao: Mapped[str] = mapped_column(String(40), nullable=False)
    entidade: Mapped[str] = mapped_column(String(60), nullable=False)
    entidade_id: Mapped[str | None] = mapped_column(String(36))
    dados_antes: Mapped[dict | None] = mapped_column(JSON)
    dados_depois: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(60))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, nullable=False)


# ---------------------------------------------------------------- 22. catálogos (dados mestre) — Fase 2
class CatalogItem(CriacaoMixin, Base):
    """Item de uma lista gerida no menu Catálogos (minerais, alterações, parâmetros, CRM, ...).

    Litologias e laboratórios têm tabelas próprias (já existiam) e aparecem no mesmo menu.
    ``atributos`` guarda os campos próprios de cada tipo (ex.: unidade e limite de detecção de um
    parâmetro analítico; tipo de commodity de um mineral).
    """
    __tablename__ = "catalog_items"
    __table_args__ = (
        UniqueConstraint("company_id", "tipo", "codigo", name="uq_catalog_items_company_tipo_codigo"),
        Index("ix_catalog_items_company_tipo", "company_id", "tipo"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(40), nullable=False)
    codigo: Mapped[str] = mapped_column(String(60), nullable=False)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text)
    ordem: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    atributos: Mapped[dict | None] = mapped_column(JSON)


# ---------------------------------------------------------------- 23. registo das importações (F6-12)
class ImportLog(Base):
    """F6-12: registo de cada importação gravada (ou recusada por erros), com o relatório de erros."""
    __tablename__ = "import_logs"
    __table_args__ = (Index("ix_import_logs_company_criado", "company_id", "criado_em"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    entidade: Mapped[str] = mapped_column(String(40), nullable=False)
    ficheiro: Mapped[str] = mapped_column(String(255), nullable=False)
    estado: Mapped[str] = mapped_column(String(20), nullable=False)  # importado / com_erros / falhou
    linhas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    criados: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    erros: Mapped[list | None] = mapped_column(JSON)  # [{"linha": n, "mensagem": "..."}]
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, nullable=False)


# ---------------------------------------------------------------- 21. notificações (sino)
class Notificacao(Base):
    """Aviso para quem tem de agir no passo seguinte do fluxo (amostra enviada, resultado por validar…)."""
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_lida", "user_id", "lida_em"),
        Index("ix_notifications_user_chave", "user_id", "chave"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=novo_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(40), nullable=False)
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    mensagem: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(255))
    # agrupa avisos repetidos (ex.: vários resultados por validar no mesmo projecto) num só, enquanto não for lido
    chave: Mapped[str | None] = mapped_column(String(120))
    lida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, nullable=False)
