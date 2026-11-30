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

    @property
    def avisos(self) -> list[str]:
        """F1-07: aprofundar o furo além do previsto é normal — fica como aviso, não bloqueia."""
        if self.profundidade_final is not None and self.profundidade_prevista is not None \
                and self.profundidade_final > self.profundidade_prevista:
            excesso = round(self.profundidade_final - self.profundidade_prevista, 2)
            return [f"Profundidade final excede a prevista em {excesso:g} m (furo aprofundado)"]
        return []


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
    metadados: Mapped[dict | None] = mapped_column(JSON)
    criado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_por: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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

    @property
    def unidade_metal(self) -> str | None:
        """F1-03: unidade em que o metal contido está expresso (t, kg, oz, ct)."""
        from app.services.geo import unidade_metal
        return unidade_metal(self.unidade_teor)

    @property
    def avisos(self) -> list[str]:
        from app.services.geo import avisos_estimativa
        avisos = avisos_estimativa(self.densidade)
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
