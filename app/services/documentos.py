"""Documentos PDF e Word a partir de uma lista de blocos — usado pelos relatórios da Fase 6.

Um documento é ``Documento(titulo, cabecalho, blocos)``; cada bloco é um dos seguintes:

- ``Titulo(texto, nivel=1)``
- ``Texto(texto, italico=False)``
- ``Tabela(colunas, linhas, larguras=None, totais=None)`` — larguras em proporção (somam qualquer valor)
- ``Quebra()`` — nova página

O mesmo documento sai em PDF (reportlab) ou Word (python-docx), com a mesma estrutura.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.services.table1 import _fontes_pdf

TIPO_PDF = "application/pdf"
TIPO_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@dataclass
class Titulo:
    texto: str
    nivel: int = 1


@dataclass
class Texto:
    texto: str
    italico: bool = False


@dataclass
class Tabela:
    colunas: list[str]
    linhas: list[list[Any]]
    larguras: list[float] | None = None
    totais: list[Any] | None = None


@dataclass
class Quebra:
    pass


@dataclass
class Documento:
    titulo: str
    cabecalho: list[tuple[str, Any]] = field(default_factory=list)
    blocos: list = field(default_factory=list)
    paisagem: bool = True


def numero(valor: Any, casas: int = 2) -> str:
    """Formato português: espaço nos milhares e vírgula decimal; vazio = «—»."""
    if valor is None or valor == "":
        return "—"
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, int):
        return f"{valor:,}".replace(",", " ")
    if isinstance(valor, float):
        return f"{valor:,.{casas}f}".replace(",", " ").replace(".", ",")
    return str(valor)


def _celula(valor: Any) -> str:
    if isinstance(valor, float):
        return numero(valor, 2 if abs(valor) >= 1 or valor == 0 else 4)
    return numero(valor)


def nome_ficheiro(texto: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in texto)[:80] or "relatorio"


# ---------------------------------------------------------------- PDF
def pdf(doc: Documento) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    fonte, negrito = _fontes_pdf()
    estilos = getSampleStyleSheet()
    normal = ParagraphStyle("n", parent=estilos["BodyText"], fontName=fonte, fontSize=8.5, leading=10.5)
    celula = ParagraphStyle("c", parent=normal, fontSize=7.5, leading=9)
    cab = ParagraphStyle("h", parent=celula, fontName=negrito, textColor=colors.white)
    tot = ParagraphStyle("t", parent=celula, fontName=negrito)
    titulos = {1: ParagraphStyle("t1", parent=estilos["Heading2"], fontName=negrito),
               2: ParagraphStyle("t2", parent=estilos["Heading3"], fontName=negrito)}
    grande = ParagraphStyle("tt", parent=estilos["Title"], fontName=negrito)

    tamanho = landscape(A4) if doc.paisagem else A4
    margem = 14 * mm
    util = tamanho[0] - 2 * margem
    saida = io.BytesIO()
    pdf_doc = SimpleDocTemplate(saida, pagesize=tamanho, leftMargin=margem, rightMargin=margem,
                                topMargin=12 * mm, bottomMargin=12 * mm, title=doc.titulo)

    def p(texto: Any, estilo=celula):
        return Paragraph(escape(_celula(texto)).replace("\n", "<br/>"), estilo)

    corpo: list = [Paragraph(escape(doc.titulo), grande)]
    if doc.cabecalho:
        corpo.append(Paragraph(" · ".join(f"<b>{escape(str(r))}</b>: {escape(_celula(v))}"
                                          for r, v in doc.cabecalho), normal))
    for bloco in doc.blocos:
        if isinstance(bloco, Titulo):
            corpo += [Spacer(1, 4 * mm), Paragraph(escape(bloco.texto), titulos.get(bloco.nivel, titulos[2]))]
        elif isinstance(bloco, Texto):
            texto = escape(bloco.texto).replace("\n", "<br/>")
            corpo.append(Paragraph(f"<i>{texto}</i>" if bloco.italico else texto, normal))
        elif isinstance(bloco, Quebra):
            corpo.append(PageBreak())
        elif isinstance(bloco, Tabela):
            if not bloco.linhas:
                corpo.append(Paragraph("<i>Sem registos.</i>", normal))
                continue
            pesos = bloco.larguras or [1] * len(bloco.colunas)
            total_pesos = sum(pesos)
            larguras = [util * w / total_pesos for w in pesos]
            dados = [[p(c, cab) for c in bloco.colunas]] + [[p(v) for v in linha] for linha in bloco.linhas]
            estilo = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
                      ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3D33")),
                      ("VALIGN", (0, 0), (-1, -1), "TOP")]
            if bloco.totais:
                dados.append([p(v, tot) for v in bloco.totais])
                estilo.append(("BACKGROUND", (0, len(dados) - 1), (-1, len(dados) - 1), colors.HexColor("#EEF2EF")))
            tabela = Table(dados, colWidths=larguras, repeatRows=1)
            tabela.setStyle(TableStyle(estilo))
            corpo += [Spacer(1, 2 * mm), tabela]
    corpo += [Spacer(1, 6 * mm), Paragraph(f"<i>Gerado pelo CLACS GeoModel em "
                                           f"{datetime.now().strftime('%d/%m/%Y %H:%M')}</i>", normal)]
    pdf_doc.build(corpo)
    return saida.getvalue()


# ---------------------------------------------------------------- Word
def docx(doc: Documento) -> bytes:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.shared import Pt

    d = Document()
    if doc.paisagem:
        seccao = d.sections[0]
        seccao.orientation = WD_ORIENT.LANDSCAPE
        seccao.page_width, seccao.page_height = seccao.page_height, seccao.page_width
    estilo = d.styles["Normal"]
    estilo.font.name = "Calibri"
    estilo.font.size = Pt(10)
    d.add_heading(doc.titulo, 0)
    for rotulo, valor in doc.cabecalho:
        par = d.add_paragraph()
        par.add_run(f"{rotulo}: ").bold = True
        par.add_run(_celula(valor))
    for bloco in doc.blocos:
        if isinstance(bloco, Titulo):
            d.add_heading(bloco.texto, level=min(bloco.nivel, 3))
        elif isinstance(bloco, Texto):
            par = d.add_paragraph()
            par.add_run(bloco.texto).italic = bloco.italico
        elif isinstance(bloco, Quebra):
            d.add_page_break()
        elif isinstance(bloco, Tabela):
            if not bloco.linhas:
                d.add_paragraph().add_run("Sem registos.").italic = True
                continue
            tabela = d.add_table(rows=1, cols=len(bloco.colunas))
            tabela.style = "Light Grid Accent 1"
            for i, c in enumerate(bloco.colunas):
                tabela.rows[0].cells[i].text = c
            for linha in bloco.linhas + ([bloco.totais] if bloco.totais else []):
                celulas = tabela.add_row().cells
                for i, v in enumerate(linha):
                    celulas[i].text = _celula(v)
            if bloco.totais:
                for c in tabela.rows[-1].cells:
                    for par in c.paragraphs:
                        for r in par.runs:
                            r.bold = True
    d.add_paragraph().add_run(f"Gerado pelo CLACS GeoModel em {datetime.now().strftime('%d/%m/%Y %H:%M')}").italic = True
    saida = io.BytesIO()
    d.save(saida)
    return saida.getvalue()


def gerar(doc: Documento, formato: str) -> tuple[bytes, str, str]:
    """Devolve (conteúdo, tipo MIME, extensão)."""
    if formato == "docx":
        return docx(doc), TIPO_DOCX, "docx"
    if formato == "pdf":
        return pdf(doc), TIPO_PDF, "pdf"
    raise ValueError("Formato: pdf ou docx")
