"""Semeia permissões, o super administrador e, opcionalmente, uma empresa demo.

Uso:
    python scripts/seed.py
    python scripts/seed.py --sem-demo
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import (  # noqa: E402
    AssayResult, Company, CompanyUser, DrillHole, DrillInterval, DrillSurvey,
    GeologicalDomain, GeologicalModel, Laboratory, Lithology, ModelVersion, Project,
    ResourceEstimate, Sample, User,
)
from app.security import hash_senha  # noqa: E402
from app.services.geo import calcular_estimativa  # noqa: E402
from app.services.catalogos import semear_catalogos  # noqa: E402
from app.services.perfis import criar_perfis_empresa, semear_permissoes  # noqa: E402


def _utilizador(db, nome: str, email: str, senha: str, empresa: Company | None = None,
                papel=None, superadmin: bool = False) -> User:
    email = email.strip().lower()
    utilizador = db.scalar(select(User).where(User.email == email))
    if utilizador is None:
        utilizador = User(nome=nome, email=email, senha_hash=hash_senha(senha),
                          superadmin=superadmin, activo=True)
        db.add(utilizador)
        db.flush()
    else:
        utilizador.superadmin = utilizador.superadmin or superadmin
    if empresa is not None and papel is not None:
        membro = db.scalar(select(CompanyUser).where(
            CompanyUser.company_id == empresa.id, CompanyUser.user_id == utilizador.id))
        if membro is None:
            db.add(CompanyUser(company_id=empresa.id, user_id=utilizador.id,
                               role_id=papel.id, activo=True))
    return utilizador


def _criar_demo(db, empresa: Company) -> None:
    papeis = {papel.codigo: papel for papel in criar_perfis_empresa(db, empresa.id)}
    semear_catalogos(db, empresa.id)  # Fase 2: catálogos iniciais
    gestor = _utilizador(db, "Gestor Demo", "gestor@clacs.ao", "Demo12345",
                         empresa, papeis["company_admin"])
    geologo = _utilizador(db, "Geólogo Demo", "geologo@clacs.ao", "Demo12345",
                          empresa, papeis["geologist"])
    _utilizador(db, "Técnico de Laboratório Demo", "laboratorio@clacs.ao", "Demo12345",
                empresa, papeis["lab_technician"])
    _utilizador(db, "Engenheiro de Minas Demo", "engenheiro@clacs.ao", "Demo12345",
                empresa, papeis["mining_engineer"])
    _utilizador(db, "Auditor Demo", "auditor@clacs.ao", "Demo12345",
                empresa, papeis["auditor"])

    if db.scalar(select(Project).where(Project.company_id == empresa.id).limit(1)):
        return

    projeto_cobre = Project(
        company_id=empresa.id, codigo="PRJ-001", nome="Projecto Cobre Catoca",
        descricao="Projecto de exploração de cobre no leste de Angola.",
        mineral="cobre", tipo_commodity="metálica", concessao="CONC-2026-001", provincia="Lunda Sul",
        municipio="Catoca", area_km2=120.5, estado="activo", gestor_id=gestor.id,
        geometria={"type": "Point", "coordinates": [20.1, -9.4]},
    )
    projeto_ouro = Project(
        company_id=empresa.id, codigo="PRJ-002", nome="Projecto Ouro Luena",
        descricao="Alvos auríferos na província do Moxico.",
        mineral="ouro", tipo_commodity="metálica", concessao="CONC-2026-002", provincia="Moxico",
        municipio="Luena", area_km2=85.0, estado="planeado", gestor_id=geologo.id,
        geometria={"type": "Point", "coordinates": [19.9, -11.8]},
    )
    # Fase 3: projecto de diamantes com polígono da concessão e alvos kimberlíticos
    projeto_diamante = Project(
        company_id=empresa.id, codigo="PRJ-003", nome="Projecto Diamantes Lunda Norte",
        descricao="Prospecção de kimberlitos: alvos geofísicos em teste.",
        mineral="diamante", tipo_commodity="diamante", concessao="CONC-2026-003", provincia="Lunda Norte",
        municipio="Lucapa", area_km2=100.0, estado="activo", gestor_id=gestor.id,
        sistema_coordenadas="UTM34S",
        geometria={"type": "Polygon", "coordinates": [[[20.70, -8.40], [20.79, -8.40], [20.79, -8.49],
                                                       [20.70, -8.49], [20.70, -8.40]]]},
    )
    db.add_all([projeto_cobre, projeto_ouro, projeto_diamante])
    db.flush()
    from app.models import Target
    from app.services.coordenadas import geo_para_utm
    for codigo, origem, lat, lon, estado, prioridade in (
        ("Luax075", "geofisica_magnetica", -8.42, 20.72, "kimberlito_confirmado", "alta"),
        ("Luax076", "geofisica_gravimetria", -8.45, 20.75, "testada", "alta"),
        ("Luax077", "minerais_indicadores", -8.47, 20.77, "anomalia", "media"),
        ("Luax078", "geofisica_em", -8.43, 20.78, "anomalia", "baixa"),
    ):
        x, y, _, _ = geo_para_utm(lat, lon, zona=34)
        db.add(Target(company_id=empresa.id, project_id=projeto_diamante.id, codigo=codigo, origem=origem,
                      latitude=lat, longitude=lon, centro_x=x, centro_y=y, sistema_coordenadas="UTM34S",
                      area_ha=12.0, estado=estado, prioridade=prioridade))
    db.flush()
    # Fase 4: amostra volumétrica tratada na lavaria, resultado de diamantes e minerais indicadores
    from datetime import date, timedelta
    from app.models import DiamondResult, IndicatorMineral, PlantProcessing
    alvo = db.scalar(select(Target).where(Target.codigo == "Luax075", Target.company_id == empresa.id))
    hoje = date.today()
    bulk = Sample(company_id=empresa.id, project_id=projeto_diamante.id, target_id=alvo.id, codigo="BLK-001",
                  tipo="volumetrica", volume_m3=12.0, massa_humida_kg=31200, massa_seca_kg=28800,
                  latitude=-8.42, longitude=20.72, sistema_coordenadas="UTM34S",
                  destino="lavaria_geologica", lote="GR-2026-001", data_recolha=hoje - timedelta(days=20),
                  data_envio=hoje - timedelta(days=15), data_recepcao=hoje - timedelta(days=14), estado="analisada",
                  custodia={"entregue_por": "Técnico de campo", "recebido_por": "Lavaria", "data": (hoje - timedelta(days=14)).isoformat(),
                            "selos": "S-1001/S-1002"})
    indicador = Sample(company_id=empresa.id, project_id=projeto_diamante.id, target_id=alvo.id, codigo="MI-001",
                       tipo="minerais_indicadores", fracao_mm="0,3–2,0", massa_seca_kg=20.0, latitude=-8.43,
                       longitude=20.73, sistema_coordenadas="UTM34S", destino="laboratorio_externo", estado="analisada",
                       laboratory_id=None)
    db.add_all([bulk, indicador])
    db.flush()
    proc = PlantProcessing(company_id=empresa.id, sample_id=bulk.id, data_entrada=hoje - timedelta(days=14),
                           data_tratamento=hoje - timedelta(days=12), massa_tratada_t=28.5, corte_inferior_mm=1.0,
                           corte_superior_mm=32.0, metodo_concentracao="DMS", massa_concentrado_kg=57.0)
    db.add(proc)
    db.flush()
    db.add(DiamondResult(company_id=empresa.id, sample_id=bulk.id, processing_id=proc.id, numero_pedras=9,
                         peso_total_ct=7.4, maior_pedra_ct=2.3, data_resultado=hoje - timedelta(days=10),
                         distribuicao={"+3": {"pedras": 4, "ct": 0.9}, "+7": {"pedras": 3, "ct": 2.1},
                                       "+11": {"pedras": 2, "ct": 4.4}},
                         qualidade={"gema_pct": 45, "quase_gema_pct": 25, "industrial_pct": 30}))
    db.add(IndicatorMineral(company_id=empresa.id, sample_id=indicador.id, mineral="granada", fracao_mm="0,3–2,0",
                            contagem_graos=14, analises=[{"grao": "1", "cr2o3": 8.2, "cao": 3.1, "mgo": 21.0, "tio2": 0.03},
                                                         {"grao": "2", "cr2o3": 5.0, "cao": 5.9, "mgo": 20.1, "tio2": 0.21},
                                                         {"grao": "3", "cr2o3": 10.5, "cao": 4.2, "mgo": 22.3, "tio2": 0.02}]))
    db.flush()

    litologias = {}
    for codigo, nome, cor in (
        ("GRN", "Granito", "#d9a066"),
        ("XST", "Xisto", "#6b8e23"),
        ("QTZ", "Quartzito", "#d3d3d3"),
    ):
        litologia = Lithology(company_id=empresa.id, codigo=codigo, nome=nome, cor=cor)
        db.add(litologia)
        litologias[codigo] = litologia
    db.flush()

    furos = []
    for codigo, nome, x, y, z, prevista, final, estado in (
        ("FUR-001", "Furo de confirmação 1", 10.0, 20.0, 1200.0, 250.0, 180.0, "concluido"),
        ("FUR-002", "Furo de extensão 2", 35.0, 42.0, 1185.0, 300.0, 220.0, "em_sondagem"),
    ):
        furo = DrillHole(
            company_id=empresa.id, project_id=projeto_cobre.id, codigo=codigo, nome=nome,
            tipo="diamantado", estado=estado, x=x, y=y, z=z, azimute=90.0, inclinacao=-60.0,
            profundidade_prevista=prevista, profundidade_final=final, sonda="RIG-01",
            geologo_id=geologo.id,
        )
        db.add(furo)
        furos.append(furo)
    db.flush()

    for furo in furos:
        for profundidade, azimute, inclinacao in (
            (0.0, 90.0, -60.0), (50.0, 91.0, -61.0), (100.0, 92.0, -62.0),
            (150.0, 93.0, -63.0),
        ):
            if profundidade <= (furo.profundidade_final or 0):
                db.add(DrillSurvey(company_id=empresa.id, drill_hole_id=furo.id,
                                   profundidade=profundidade, azimute=azimute,
                                   inclinacao=inclinacao, metodo="gyro"))
        for de, ate, codigo_litologia, alteracao in (
            (0.0, 20.0, "GRN", "Sã"), (20.0, 80.0, "XST", "Sericitização"),
            (80.0, furo.profundidade_final or 100.0, "QTZ", "Silicificação"),
        ):
            db.add(DrillInterval(
                company_id=empresa.id, drill_hole_id=furo.id, de=de, ate=ate,
                lithology_id=litologias[codigo_litologia].id, alteracao=alteracao,
                recuperacao_pct=95.0, rqd_pct=80.0,
            ))
    db.flush()

    laboratorio = Laboratory(
        company_id=empresa.id, codigo="ALS", nome="ALS Angola",
        contacto="Laboratório ALS", email="lab@als.ao", telefone="+244 923 000 000",
        pais="Angola", acreditacao="ISO/IEC 17025",
    )
    db.add(laboratorio)
    db.flush()

    amostras = []
    for codigo, de, ate, furo in (
        ("AM-001", 10.0, 12.0, furos[0]),
        ("AM-002", 30.0, 32.0, furos[0]),
        ("AM-003", 90.0, 92.0, furos[0]),
        ("AM-004", 40.0, 42.0, furos[1]),
    ):
        amostra = Sample(
            company_id=empresa.id, project_id=projeto_cobre.id, drill_hole_id=furo.id,
            codigo=codigo, tipo="testemunho", de=de, ate=ate, peso_kg=5.5,
            estado="analisada", recolhido_por=geologo.nome,
        )
        db.add(amostra)
        amostras.append(amostra)
    db.flush()

    for amostra, parametro, valor, unidade, metodo in (
        (amostras[0], "Cu", 1.2, "%", "ICP-OES"),
        (amostras[1], "Cu", 0.8, "%", "ICP-OES"),
        (amostras[2], "Au", 0.5, "g/t", "FA-AAS"),
        (amostras[3], "Cu", 0.65, "%", "ICP-OES"),
    ):
        db.add(AssayResult(
            company_id=empresa.id, sample_id=amostra.id, laboratory_id=laboratorio.id,
            parametro=parametro, valor=valor, unidade=unidade, metodo=metodo,
            estado="validado", validado_por=gestor.id,
        ))

    modelo = GeologicalModel(
        company_id=empresa.id, project_id=projeto_cobre.id, nome="Modelo Geológico 2026",
        descricao="Modelo de domínios mineralizados do Projecto Cobre Catoca.",
        tipo="combinado", estado="validado", versao_actual=1, criado_por=geologo.id,
    )
    db.add(modelo)
    db.flush()
    db.add(GeologicalDomain(
        company_id=empresa.id, model_id=modelo.id, codigo="DOM-1",
        nome="Domínio mineralizado principal", cor="#ff6600",
        lithology_id=litologias["QTZ"].id,
    ))
    db.add(ModelVersion(
        company_id=empresa.id, model_id=modelo.id, numero_versao=1,
        nome="Versão inicial", estado="validado", formato="obj",
        ficheiro_chave="modelos/catoca-v1.obj", ficheiro_url="https://files.local/catoca-v1.obj",
        criado_por=geologo.id, validado_por=gestor.id,
        metadados={"vertices": 152340, "faces": 304680},
    ))

    from datetime import datetime, timezone
    pessoa_competente = {"nome": "Ana Domingos", "organismo": "SACNASP", "numero_membro": "400123/15"}
    volume, densidade, corte, teor = 1_000_000.0, 2.7, 0.5, 1.2
    tonelagem, metal = calcular_estimativa(volume, densidade, teor, "%")  # metal = t × teor médio
    db.add(ResourceEstimate(
        company_id=empresa.id, project_id=projeto_cobre.id, model_id=modelo.id,
        nome="Estimativa inicial de cobre", metodo="idw", commodity="Cu",
        teor_corte=corte, teor_medio=teor, unidade_teor="%", densidade=densidade, estado="validado",
        volume_m3=volume, tonelagem=tonelagem, metal_contido=metal,
        parametros={"blocos": 12000, "dimensao_bloco_m": [10, 10, 5]},
        versao=1, criado_por=geologo.id, validado_por=gestor.id,
        # Fase 5: classificação GKZ com dupla apresentação JORC
        dominio="Domínio mineralizado principal", data_referencia=date.today(),
        metodologia="GKZ", categoria="C2", metodologia_secundaria="JORC", categoria_secundaria="Inferido",
        classificacao_por=gestor.id, classificacao_em=datetime.now(timezone.utc),
        classificacao_justificacao="Malha de avaliação; correspondência C2 → Inferido confirmada pela PC",
        pessoa_competente=pessoa_competente, edicao_codigo="JORC2012",
    ))
    # Fase 5: metodologia, fase e entregáveis dos projectos de demonstração
    from app.services.metodologias import entregaveis_da_fase
    projeto_cobre.metodologia, projeto_cobre.metodologia_secundaria = "GKZ", "JORC"
    projeto_cobre.grupo_complexidade, projeto_cobre.edicao_codigo = "II", "JORC2012"
    projeto_cobre.pessoa_competente = pessoa_competente
    projeto_cobre.condicionantes = {"TC": 0.3, "TMI": 0.5, "EMIN": 2.0}
    projeto_cobre.fase_codigo = "GKZ-3"
    projeto_cobre.entregaveis = entregaveis_da_fase(db, empresa.id, "GKZ-3")
    projeto_diamante.metodologia, projeto_diamante.edicao_codigo = "SAMREC", "SAMREC2016"
    projeto_diamante.pessoa_competente = pessoa_competente
    projeto_diamante.fase_codigo = "JORC-2"
    projeto_diamante.entregaveis = entregaveis_da_fase(db, empresa.id, "JORC-2")
    # F5-06: exemplo de verificação da Geóloga
    alvo = db.scalar(select(Target).where(Target.codigo == "Luax075", Target.company_id == empresa.id))
    db.add(ResourceEstimate(
        company_id=empresa.id, project_id=projeto_diamante.id, target_id=alvo.id if alvo else None,
        nome="Luax075 — fácies TKB", metodo="manual", commodity="Diamante", unidade_teor="ct/100t",
        volume_m3=1_000_000, densidade=2.4, teor_medio=25, tonelagem=2_400_000, metal_contido=600_000,
        corte_inferior_mm=1.0, valor_usd_ct=150, dominio="TKB", data_referencia=date.today(),
        metodologia="SAMREC", categoria="Inferido", edicao_codigo="SAMREC2016", pessoa_competente=pessoa_competente,
        classificacao_por=gestor.id, classificacao_em=datetime.now(timezone.utc),
        classificacao_justificacao="Amostragem volumétrica limitada a um poço; malha insuficiente para Indicado",
        estado="rascunho", versao=1, criado_por=geologo.id,
    ))
    db.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="Semeia a base de dados do CLACS GeoModel")
    parser.add_argument("--sem-demo", action="store_true", help="Não criar a empresa e dados demo")
    argumentos = parser.parse_args()

    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        semear_permissoes(db)
        _utilizador(db, "Administrador CLACS", settings.admin_email, settings.admin_password,
                    superadmin=True)

        if not argumentos.sem_demo:
            empresa = db.scalar(select(Company).where(Company.slug == "clacs-demo"))
            if empresa is None:
                empresa = Company(
                    nome="CLACS Mineração Demo", slug="clacs-demo", nif="5000000000",
                    pais="Angola", provincia="Luanda", cidade="Luanda", moeda="AOA",
                    fuso_horario="Africa/Luanda",
                )
                db.add(empresa)
                db.flush()
            _criar_demo(db, empresa)

        db.commit()
        print("Base de dados semeada com sucesso.")
        print(f"Super administrador: {settings.admin_email}")
        if not argumentos.sem_demo:
            print("Empresa demo: clacs-demo")
            print("Gestor demo: gestor@clacs.ao / Demo12345")
            print("Geólogo demo: geologo@clacs.ao / Demo12345")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
