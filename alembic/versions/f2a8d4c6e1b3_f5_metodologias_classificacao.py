"""Fase 5: classificação de recursos, diamantes nas estimativas, metodologia e fase do projecto, Table 1

Revision ID: f2a8d4c6e1b3
Revises: e7f1c3a5b9d2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f2a8d4c6e1b3"
down_revision: Union[str, None] = "e7f1c3a5b9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colunas(tabela: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(tabela)}


ESTIMATIVAS = {
    "dominio": lambda: sa.Column("dominio", sa.String(120)),
    "target_id": lambda: sa.Column("target_id", sa.String(36)),
    "data_referencia": lambda: sa.Column("data_referencia", sa.Date()),
    "metodologia": lambda: sa.Column("metodologia", sa.String(20)),
    "edicao_codigo": lambda: sa.Column("edicao_codigo", sa.String(40)),
    "categoria": lambda: sa.Column("categoria", sa.String(40)),
    "metodologia_secundaria": lambda: sa.Column("metodologia_secundaria", sa.String(20)),
    "categoria_secundaria": lambda: sa.Column("categoria_secundaria", sa.String(40)),
    "classificacao_por": lambda: sa.Column("classificacao_por", sa.String(36)),
    "classificacao_em": lambda: sa.Column("classificacao_em", sa.DateTime(timezone=True)),
    "classificacao_justificacao": lambda: sa.Column("classificacao_justificacao", sa.Text()),
    "pessoa_competente": lambda: sa.Column("pessoa_competente", sa.JSON()),
    "corte_inferior_mm": lambda: sa.Column("corte_inferior_mm", sa.Float()),
    "valor_usd_ct": lambda: sa.Column("valor_usd_ct", sa.Float()),
    "criterios": lambda: sa.Column("criterios", sa.JSON()),
    "table1": lambda: sa.Column("table1", sa.JSON()),
}

PROJECTOS = {
    "metodologia": lambda: sa.Column("metodologia", sa.String(20)),
    "metodologia_secundaria": lambda: sa.Column("metodologia_secundaria", sa.String(20)),
    "grupo_complexidade": lambda: sa.Column("grupo_complexidade", sa.String(4)),
    "edicao_codigo": lambda: sa.Column("edicao_codigo", sa.String(40)),
    "pessoa_competente": lambda: sa.Column("pessoa_competente", sa.JSON()),
    "fase_codigo": lambda: sa.Column("fase_codigo", sa.String(40)),
    "entregaveis": lambda: sa.Column("entregaveis", sa.JSON()),
    "condicionantes": lambda: sa.Column("condicionantes", sa.JSON()),
}


def upgrade() -> None:
    # partes podem já existir (criadas no arranque com AUTO_CRIAR_TABELAS)
    for tabela, colunas in (("resource_estimates", ESTIMATIVAS), ("projects", PROJECTOS)):
        existentes = _colunas(tabela)
        faltam = [nome for nome in colunas if nome not in existentes]
        if faltam:
            with op.batch_alter_table(tabela) as t:
                for nome in faltam:
                    t.add_column(colunas[nome]())


def downgrade() -> None:
    for tabela, colunas in (("resource_estimates", ESTIMATIVAS), ("projects", PROJECTOS)):
        existentes = _colunas(tabela)
        with op.batch_alter_table(tabela) as t:
            for nome in colunas:
                if nome in existentes:
                    t.drop_column(nome)
