"""Fase 4: amostras (QA/QC, bulk, custódia), lavaria, <LD, lotes QA/QC, diamantes e minerais indicadores

Revision ID: e7f1c3a5b9d2
Revises: d5e8b2c4a6f1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e7f1c3a5b9d2"
down_revision: Union[str, None] = "d5e8b2c4a6f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tabelas() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _colunas(tabela: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(tabela)}


def _tempos():
    return [sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
            sa.Column("actualizado_em", sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    # partes podem já existir (criadas no arranque com AUTO_CRIAR_TABELAS)
    if "tipo_commodity" not in _colunas("projects"):
        with op.batch_alter_table("projects") as t:
            t.add_column(sa.Column("tipo_commodity", sa.String(20)))
    if "abaixo_ld" not in _colunas("assay_results"):
        with op.batch_alter_table("assay_results") as t:
            t.add_column(sa.Column("abaixo_ld", sa.Boolean(), nullable=False, server_default=sa.false()))

    novas = {
        "qaqc_tipo": sa.Column("qaqc_tipo", sa.String(20), nullable=False, server_default="normal"),
        "crm_id": sa.Column("crm_id", sa.String(36)),
        "amostra_original_id": sa.Column("amostra_original_id", sa.String(36)),
        "latitude": sa.Column("latitude", sa.Float()), "longitude": sa.Column("longitude", sa.Float()),
        "x": sa.Column("x", sa.Float()), "y": sa.Column("y", sa.Float()),
        "sistema_coordenadas": sa.Column("sistema_coordenadas", sa.String(40)),
        "volume_m3": sa.Column("volume_m3", sa.Float()),
        "massa_humida_kg": sa.Column("massa_humida_kg", sa.Float()),
        "massa_seca_kg": sa.Column("massa_seca_kg", sa.Float()),
        "fracao_mm": sa.Column("fracao_mm", sa.String(40)),
        "destino": sa.Column("destino", sa.String(30)),
        "laboratory_id": sa.Column("laboratory_id", sa.String(36)),
        "lote": sa.Column("lote", sa.String(80)),
        "data_envio": sa.Column("data_envio", sa.Date()),
        "data_recepcao": sa.Column("data_recepcao", sa.Date()),
        "custodia": sa.Column("custodia", sa.JSON()),
    }
    existentes = _colunas("samples")
    em_falta = {k: v for k, v in novas.items() if k not in existentes}
    if em_falta:
        with op.batch_alter_table("samples") as t:
            for coluna in em_falta.values():
                t.add_column(coluna)
            if "crm_id" in em_falta:
                t.create_foreign_key("fk_samples_crm_id_catalog_items", "catalog_items", ["crm_id"], ["id"], ondelete="SET NULL")
            if "amostra_original_id" in em_falta:
                t.create_foreign_key("fk_samples_amostra_original_id_samples", "samples", ["amostra_original_id"], ["id"],
                                     ondelete="SET NULL")
            if "laboratory_id" in em_falta:
                t.create_foreign_key("fk_samples_laboratory_id_laboratories", "laboratories", ["laboratory_id"], ["id"],
                                     ondelete="SET NULL")

    tabelas = _tabelas()
    if "plant_processing" not in tabelas:
        op.create_table(
            "plant_processing",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sample_id", sa.String(36), sa.ForeignKey("samples.id", ondelete="CASCADE"), nullable=False),
            sa.Column("data_entrada", sa.Date(), nullable=False),
            sa.Column("data_tratamento", sa.Date()),
            sa.Column("massa_tratada_t", sa.Float()),
            sa.Column("corte_inferior_mm", sa.Float()),
            sa.Column("corte_superior_mm", sa.Float()),
            sa.Column("metodo_concentracao", sa.String(20)),
            sa.Column("massa_concentrado_kg", sa.Float()),
            sa.Column("responsavel_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("testemunhas", sa.JSON()),
            sa.Column("notas", sa.Text()),
            *_tempos(),
        )
        op.create_index("ix_plant_processing_company_sample", "plant_processing", ["company_id", "sample_id"])
    if "qaqc_batches" not in tabelas:
        op.create_table(
            "qaqc_batches",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("lote", sa.String(80), nullable=False),
            sa.Column("estado", sa.String(20), nullable=False, server_default="pendente"),
            sa.Column("comentario", sa.Text()),
            sa.Column("decidido_por", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("decidido_em", sa.DateTime(timezone=True)),
            *_tempos(),
            sa.UniqueConstraint("company_id", "project_id", "lote", name="uq_qaqc_batches_company_project_lote"),
        )
    if "diamond_results" not in tabelas:
        op.create_table(
            "diamond_results",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sample_id", sa.String(36), sa.ForeignKey("samples.id", ondelete="CASCADE"), nullable=False),
            sa.Column("processing_id", sa.String(36), sa.ForeignKey("plant_processing.id", ondelete="SET NULL")),
            sa.Column("numero_pedras", sa.Integer(), nullable=False),
            sa.Column("peso_total_ct", sa.Float(), nullable=False),
            sa.Column("maior_pedra_ct", sa.Float()),
            sa.Column("distribuicao", sa.JSON()),
            sa.Column("qualidade", sa.JSON()),
            sa.Column("data_resultado", sa.Date()),
            sa.Column("notas", sa.Text()),
            *_tempos(),
        )
        op.create_index("ix_diamond_results_company_sample", "diamond_results", ["company_id", "sample_id"])
    if "indicator_minerals" not in tabelas:
        op.create_table(
            "indicator_minerals",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sample_id", sa.String(36), sa.ForeignKey("samples.id", ondelete="CASCADE"), nullable=False),
            sa.Column("mineral", sa.String(40), nullable=False),
            sa.Column("fracao_mm", sa.String(40)),
            sa.Column("contagem_graos", sa.Integer(), nullable=False),
            sa.Column("massa_kg", sa.Float()),
            sa.Column("analises", sa.JSON()),
            sa.Column("classificacao", sa.String(20)),
            sa.Column("notas", sa.Text()),
            *_tempos(),
        )
        op.create_index("ix_indicator_minerals_company_sample", "indicator_minerals", ["company_id", "sample_id"])


def downgrade() -> None:
    for tabela in ("indicator_minerals", "diamond_results", "qaqc_batches", "plant_processing"):
        op.drop_table(tabela)
    with op.batch_alter_table("samples") as t:
        for fk in ("fk_samples_crm_id_catalog_items", "fk_samples_amostra_original_id_samples",
                   "fk_samples_laboratory_id_laboratories"):
            t.drop_constraint(fk, type_="foreignkey")
        for coluna in ("qaqc_tipo", "crm_id", "amostra_original_id", "latitude", "longitude", "x", "y",
                       "sistema_coordenadas", "volume_m3", "massa_humida_kg", "massa_seca_kg", "fracao_mm", "destino",
                       "laboratory_id", "lote", "data_envio", "data_recepcao", "custodia"):
            t.drop_column(coluna)
    with op.batch_alter_table("assay_results") as t:
        t.drop_column("abaixo_ld")
    with op.batch_alter_table("projects") as t:
        t.drop_column("tipo_commodity")
