"""Fase 1 (F1-01): teor médio na estimativa de recursos

O metal contido passa a ser tonelagem × teor médio (antes usava-se o teor de corte).

Revision ID: b7e3f1a9c2d4
Revises: a1c4e2f9b7d3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7e3f1a9c2d4"
down_revision: Union[str, None] = "a1c4e2f9b7d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # pode já ter sido acrescentada no arranque (app.services.arranque.garantir_colunas)
    colunas = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("resource_estimates")}
    if "teor_medio" in colunas:
        return
    with op.batch_alter_table("resource_estimates") as tabela:
        tabela.add_column(sa.Column("teor_medio", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("resource_estimates") as tabela:
        tabela.drop_column("teor_medio")
