"""Fase 2 (F2-01): tabela de catálogos (dados mestre)

Revision ID: c3d9a7e1f5b2
Revises: b7e3f1a9c2d4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3d9a7e1f5b2"
down_revision: Union[str, None] = "b7e3f1a9c2d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # pode já ter sido criada no arranque (AUTO_CRIAR_TABELAS)
    if "catalog_items" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "catalog_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tipo", sa.String(40), nullable=False),
        sa.Column("codigo", sa.String(60), nullable=False),
        sa.Column("nome", sa.String(160), nullable=False),
        sa.Column("descricao", sa.Text()),
        sa.Column("ordem", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("atributos", sa.JSON()),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "tipo", "codigo", name="uq_catalog_items_company_tipo_codigo"),
    )
    op.create_index("ix_catalog_items_company_tipo", "catalog_items", ["company_id", "tipo"])


def downgrade() -> None:
    op.drop_index("ix_catalog_items_company_tipo", table_name="catalog_items")
    op.drop_table("catalog_items")
