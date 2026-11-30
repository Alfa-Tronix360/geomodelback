"""Fase 3: alvos / corpos kimberlíticos, sistema de coordenadas e levantamento do colar

Revision ID: d5e8b2c4a6f1
Revises: c3d9a7e1f5b2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d5e8b2c4a6f1"
down_revision: Union[str, None] = "c3d9a7e1f5b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colunas(tabela: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(tabela)}


def upgrade() -> None:
    # partes podem já existir (criadas no arranque com AUTO_CRIAR_TABELAS)
    if "targets" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "targets",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("codigo", sa.String(60), nullable=False),
            sa.Column("nome", sa.String(160)),
            sa.Column("origem", sa.String(40), nullable=False),
            sa.Column("sistema_coordenadas", sa.String(40)),
            sa.Column("centro_x", sa.Float()),
            sa.Column("centro_y", sa.Float()),
            sa.Column("latitude", sa.Float()),
            sa.Column("longitude", sa.Float()),
            sa.Column("contorno", sa.JSON()),
            sa.Column("area_ha", sa.Float()),
            sa.Column("estado", sa.String(30), nullable=False, server_default="anomalia"),
            sa.Column("prioridade", sa.String(10), nullable=False, server_default="media"),
            sa.Column("descricao", sa.Text()),
            sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
            sa.Column("actualizado_em", sa.DateTime(timezone=True), nullable=False),
            sa.Column("eliminado_em", sa.DateTime(timezone=True)),
            sa.UniqueConstraint("company_id", "codigo", name="uq_targets_company_codigo"),
        )
        op.create_index("ix_targets_company_project", "targets", ["company_id", "project_id"])
    if "sistema_coordenadas" not in _colunas("projects"):
        with op.batch_alter_table("projects") as t:
            t.add_column(sa.Column("sistema_coordenadas", sa.String(40)))
    existentes = _colunas("drill_holes")
    with op.batch_alter_table("drill_holes") as t:
        if "sistema_coordenadas" not in existentes:
            t.add_column(sa.Column("sistema_coordenadas", sa.String(40)))
        if "metodo_levantamento" not in existentes:
            t.add_column(sa.Column("metodo_levantamento", sa.String(30)))
        if "target_id" not in existentes:
            t.add_column(sa.Column("target_id", sa.String(36)))
            t.create_foreign_key("fk_drill_holes_target_id_targets", "targets", ["target_id"], ["id"],
                                 ondelete="SET NULL")
    if "target_id" not in _colunas("samples"):
        with op.batch_alter_table("samples") as t:
            t.add_column(sa.Column("target_id", sa.String(36)))
            t.create_foreign_key("fk_samples_target_id_targets", "targets", ["target_id"], ["id"],
                                 ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("samples") as t:
        t.drop_constraint("fk_samples_target_id_targets", type_="foreignkey")
        t.drop_column("target_id")
    with op.batch_alter_table("drill_holes") as t:
        t.drop_constraint("fk_drill_holes_target_id_targets", type_="foreignkey")
        t.drop_column("target_id")
        t.drop_column("metodo_levantamento")
        t.drop_column("sistema_coordenadas")
    with op.batch_alter_table("projects") as t:
        t.drop_column("sistema_coordenadas")
    op.drop_index("ix_targets_company_project", table_name="targets")
    op.drop_table("targets")
