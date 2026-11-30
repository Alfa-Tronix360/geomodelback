"""Preparação mínima da base de dados no arranque: permissões e super administrador.

Garante que uma instalação nova (ex.: PostgreSQL vazio no Render) tem sempre um utilizador
para entrar, mesmo que o comando de arranque não corra ``scripts/seed.py``.
"""
from __future__ import annotations

import logging

from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models import User
from app.security import hash_senha
from app.services.perfis import semear_permissoes

log = logging.getLogger("geomodel.arranque")

# Colunas acrescentadas depois do esquema inicial. Com AUTO_CRIAR_TABELAS o create_all não altera
# tabelas existentes, por isso são acrescentadas aqui (a migração Alembic equivalente também existe).
COLUNAS_NOVAS: dict[str, dict[str, str]] = {
    "resource_estimates": {
        "teor_medio": "FLOAT",  # F1-01
        # Fase 5 (F5-01 a F5-05, F5-14, F5-16, F5-18)
        "dominio": "VARCHAR(120)", "target_id": "VARCHAR(36) REFERENCES targets(id) ON DELETE SET NULL",
        "data_referencia": "DATE", "metodologia": "VARCHAR(20)", "edicao_codigo": "VARCHAR(40)",
        "categoria": "VARCHAR(40)", "metodologia_secundaria": "VARCHAR(20)", "categoria_secundaria": "VARCHAR(40)",
        "classificacao_por": "VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL",
        "classificacao_em": "TIMESTAMP", "classificacao_justificacao": "TEXT", "pessoa_competente": "JSON",
        "corte_inferior_mm": "FLOAT", "valor_usd_ct": "FLOAT", "criterios": "JSON", "table1": "JSON",
    },
    "assay_results": {"abaixo_ld": "BOOLEAN NOT NULL DEFAULT FALSE"},  # F4-10
    # F3-01 / F3-02 / F3-04 / F3-05
    "projects": {
        "sistema_coordenadas": "VARCHAR(40)", "tipo_commodity": "VARCHAR(20)",
        # Fase 5 (F5-07 a F5-13, F5-15)
        "metodologia": "VARCHAR(20)", "metodologia_secundaria": "VARCHAR(20)", "grupo_complexidade": "VARCHAR(4)",
        "edicao_codigo": "VARCHAR(40)", "pessoa_competente": "JSON", "fase_codigo": "VARCHAR(40)",
        "entregaveis": "JSON", "condicionantes": "JSON",
        # FX-P-02 a FX-P-04
        "titular": "VARCHAR(160)", "titulo_numero": "VARCHAR(80)", "titulo_validade": "DATE",
        "titulo_entidade": "VARCHAR(120)", "geologo_id": "VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL",
        "orcamento_usd": "FLOAT", "metros_planeados": "FLOAT",
    },
    "drill_holes": {
        "sistema_coordenadas": "VARCHAR(40)",
        "metodo_levantamento": "VARCHAR(30)",
        "target_id": "VARCHAR(36) REFERENCES targets(id) ON DELETE SET NULL",
        # FX-S-01, FX-S-02, F6-02
        "diametro": "VARCHAR(20)", "empreiteiro": "VARCHAR(120)", "motivo_abandono": "TEXT", "custo_usd": "FLOAT",
    },
    # FX-I-01 a FX-I-03
    "drill_intervals": {
        "zona_mineralizada": "BOOLEAN", "dominio": "VARCHAR(120)", "cor": "VARCHAR(60)",
        "granulometria": "VARCHAR(60)", "grau_alteracao": "VARCHAR(20)", "xenolitos_pct": "FLOAT",
        "xenolitos_tipo": "VARCHAR(160)", "indicadores_visiveis": "BOOLEAN", "indicadores_quais": "VARCHAR(160)",
        "contacto": "VARCHAR(30)",
    },
    # F6-15 / F6-16
    "model_versions": {"software_origem": "VARCHAR(30)"},
    "geological_domains": {
        "volume_m3": "FLOAT", "validado_por": "VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL",
        "validado_em": "TIMESTAMP",
    },
    "samples": {
        "target_id": "VARCHAR(36) REFERENCES targets(id) ON DELETE SET NULL",
        # Fase 4 (F4-01 a F4-07)
        "qaqc_tipo": "VARCHAR(20) NOT NULL DEFAULT 'normal'",
        "crm_id": "VARCHAR(36) REFERENCES catalog_items(id) ON DELETE SET NULL",
        "amostra_original_id": "VARCHAR(36) REFERENCES samples(id) ON DELETE SET NULL",
        "latitude": "FLOAT", "longitude": "FLOAT", "x": "FLOAT", "y": "FLOAT",
        "sistema_coordenadas": "VARCHAR(40)",
        "volume_m3": "FLOAT", "massa_humida_kg": "FLOAT", "massa_seca_kg": "FLOAT",
        "fracao_mm": "VARCHAR(40)", "destino": "VARCHAR(30)",
        "laboratory_id": "VARCHAR(36) REFERENCES laboratories(id) ON DELETE SET NULL",
        "lote": "VARCHAR(80)", "data_envio": "DATE", "data_recepcao": "DATE", "custodia": "JSON",
    },
}


def garantir_colunas() -> None:
    from sqlalchemy import inspect, text

    from app.database import engine
    inspector = inspect(engine)
    tabelas = set(inspector.get_table_names())
    with engine.begin() as ligacao:
        for tabela, colunas in COLUNAS_NOVAS.items():
            if tabela not in tabelas:
                continue
            existentes = {c["name"] for c in inspector.get_columns(tabela)}
            for coluna, tipo in colunas.items():
                if coluna not in existentes:
                    ligacao.execute(text(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}"))
                    log.warning("Coluna acrescentada: %s.%s", tabela, coluna)


def preparar_base_de_dados() -> None:
    settings = get_settings()
    try:
        garantir_colunas()
    except Exception:
        log.exception("Falha a acrescentar colunas novas")
    email = settings.admin_email.strip().lower()
    db = SessionLocal()
    try:
        semear_permissoes(db)
        admin = db.scalar(select(User).where(User.email == email))
        if admin is None:
            db.add(User(nome="Administrador", email=email,
                        senha_hash=hash_senha(settings.admin_password),
                        superadmin=True, activo=True))
            log.warning("Super administrador criado: %s", email)
        elif settings.admin_repor_senha:
            # recuperação de acesso: ADMIN_REPOR_SENHA=true repõe a senha a partir de ADMIN_PASSWORD
            admin.senha_hash = hash_senha(settings.admin_password)
            admin.superadmin = True
            admin.activo = True
            log.warning("Senha do super administrador reposta: %s", email)
        # Fase 2: permissões do módulo Catálogos nos perfis de sistema e listas iniciais por empresa
        from app.models import Company
        from app.services.catalogos import semear_catalogos
        from app.services.perfis import sincronizar_modulos_novos
        sincronizar_modulos_novos(db)
        for company_id in db.scalars(select(Company.id).where(Company.eliminado_em.is_(None))):
            semear_catalogos(db, company_id)
        # estados automáticos: actualiza os que dependem da data (início/fim a chegar)
        from app.services.estados import recalcular_empresa
        recalcular_empresa(db, com_furos=True)
        db.commit()
    except Exception:
        db.rollback()
        log.exception("Falha a preparar a base de dados no arranque")
    finally:
        db.close()
