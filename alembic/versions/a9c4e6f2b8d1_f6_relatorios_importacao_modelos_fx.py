"""Fase 6 e itens FX: registo de importações, malhas 3D, software de origem e volume por domínio;
título mineiro, orçamento e metros planeados no projecto; diâmetro, empreiteiro, abandono e custo no
furo; campos de logging dos intervalos (zona mineralizada, xenólitos, indicadores, contacto).

Revision ID: a9c4e6f2b8d1
Revises: f2a8d4c6e1b3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a9c4e6f2b8d1"
down_revision: Union[str, None] = "f2a8d4c6e1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector():
    return sa.inspect(op.get_bind())


def _colunas(tabela: str) -> set[str]:
    return {c["name"] for c in _inspector().get_columns(tabela)}


COLUNAS = {
    "projects": {
        "titular": lambda: sa.Column("titular", sa.String(160)),
        "titulo_numero": lambda: sa.Column("titulo_numero", sa.String(80)),
        "titulo_validade": lambda: sa.Column("titulo_validade", sa.Date()),
        "titulo_entidade": lambda: sa.Column("titulo_entidade", sa.String(120)),
        "geologo_id": lambda: sa.Column("geologo_id", sa.String(36)),
        "orcamento_usd": lambda: sa.Column("orcamento_usd", sa.Float()),
        "metros_planeados": lambda: sa.Column("metros_planeados", sa.Float()),
    },
    "drill_holes": {
        "diametro": lambda: sa.Column("diametro", sa.String(20)),
        "empreiteiro": lambda: sa.Column("empreiteiro", sa.String(120)),
        "motivo_abandono": lambda: sa.Column("motivo_abandono", sa.Text()),
        "custo_usd": lambda: sa.Column("custo_usd", sa.Float()),
    },
    "drill_intervals": {
        "zona_mineralizada": lambda: sa.Column("zona_mineralizada", sa.Boolean()),
        "dominio": lambda: sa.Column("dominio", sa.String(120)),
        "cor": lambda: sa.Column("cor", sa.String(60)),
        "granulometria": lambda: sa.Column("granulometria", sa.String(60)),
        "grau_alteracao": lambda: sa.Column("grau_alteracao", sa.String(20)),
        "xenolitos_pct": lambda: sa.Column("xenolitos_pct", sa.Float()),
        "xenolitos_tipo": lambda: sa.Column("xenolitos_tipo", sa.String(160)),
        "indicadores_visiveis": lambda: sa.Column("indicadores_visiveis", sa.Boolean()),
        "indicadores_quais": lambda: sa.Column("indicadores_quais", sa.String(160)),
        "contacto": lambda: sa.Column("contacto", sa.String(30)),
    },
    "model_versions": {
        "software_origem": lambda: sa.Column("software_origem", sa.String(30)),
    },
    "geological_domains": {
        "volume_m3": lambda: sa.Column("volume_m3", sa.Float()),
        "validado_por": lambda: sa.Column("validado_por", sa.String(36)),
        "validado_em": lambda: sa.Column("validado_em", sa.DateTime(timezone=True)),
    },
}


def upgrade() -> None:
    tabelas = set(_inspector().get_table_names())
    if "import_logs" not in tabelas:
        op.create_table(
            "import_logs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("entidade", sa.String(40), nullable=False),
            sa.Column("ficheiro", sa.String(255), nullable=False),
            sa.Column("estado", sa.String(20), nullable=False),
            sa.Column("linhas", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("criados", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("erros", sa.JSON()),
            sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_import_logs_company_criado", "import_logs", ["company_id", "criado_em"])
    if "model_meshes" not in tabelas:
        op.create_table(
            "model_meshes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("model_id", sa.String(36), sa.ForeignKey("geological_models.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("version_id", sa.String(36), sa.ForeignKey("model_versions.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("domain_id", sa.String(36), sa.ForeignKey("geological_domains.id", ondelete="SET NULL")),
            sa.Column("nome", sa.String(160), nullable=False),
            sa.Column("tipo", sa.String(20), nullable=False, server_default="solido"),
            sa.Column("ficheiro", sa.String(255)),
            sa.Column("formato", sa.String(10)),
            sa.Column("vertices", sa.JSON(), nullable=False),
            sa.Column("faces", sa.JSON(), nullable=False),
            sa.Column("volume_m3", sa.Float()),
            sa.Column("cor", sa.String(20)),
            sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
            sa.Column("actualizado_em", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_model_meshes_company_version", "model_meshes", ["company_id", "version_id"])
    for tabela, colunas in COLUNAS.items():
        existentes = _colunas(tabela)
        faltam = [nome for nome in colunas if nome not in existentes]
        if faltam:
            with op.batch_alter_table(tabela) as t:
                for nome in faltam:
                    t.add_column(colunas[nome]())


def downgrade() -> None:
    for tabela, colunas in COLUNAS.items():
        existentes = _colunas(tabela)
        with op.batch_alter_table(tabela) as t:
            for nome in colunas:
                if nome in existentes:
                    t.drop_column(nome)
    tabelas = set(_inspector().get_table_names())
    if "model_meshes" in tabelas:
        op.drop_table("model_meshes")
    if "import_logs" in tabelas:
        op.drop_table("import_logs")
