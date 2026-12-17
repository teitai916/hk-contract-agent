"""Reproducible PDF renderer that replaces variable pages and preserves locked terms."""

from __future__ import annotations

import hashlib
import os
from xml.sax.saxutils import escape
from io import BytesIO
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .particulars_schema import PARTICULARS_SCHEMA


TEMPLATE_SHA256 = "20E97BCEF3AC12854B39D0D1B4E8429E1ABC19C90E31BF80663DA3E048599A21"
VARIABLE_PAGE_INDICES = {0, 6, *range(7, 17), 74, 75}
DEFAULT_CJK_FONT = os.getenv("CONTRACT_CJK_FONT", "C:/Windows/Fonts/simsun.ttc")
DEFAULT_ITALIC_FONT = os.getenv("CONTRACT_CJK_ITALIC_FONT", "C:/Windows/Fonts/STKAITI.TTF")


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _register_fonts(cjk_font: str = DEFAULT_CJK_FONT, italic_font: str = DEFAULT_ITALIC_FONT) -> None:
    if "ContractCJK" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("ContractCJK", cjk_font, subfontIndex=0 if cjk_font.lower().endswith(".ttc") else 0))
    if "ContractCJKItalic" not in pdfmetrics.getRegisteredFontNames():
        chosen = italic_font if Path(italic_font).is_file() else cjk_font
        pdfmetrics.registerFont(TTFont("ContractCJKItalic", chosen, subfontIndex=0 if chosen.lower().endswith(".ttc") else 0))
    registerFontFamily("ContractCJK", normal="ContractCJK", bold="ContractCJK", italic="ContractCJKItalic", boldItalic="ContractCJKItalic")


def _header(canvas, doc, contract_number: str, watermark: bool) -> None:
    canvas.saveState()
    width, height = A4
    canvas.setFont("ContractCJK", 8)
    canvas.drawString(18 * mm, height - 12 * mm, f"合約編號：{contract_number}")
    canvas.setStrokeColor(colors.grey)
    canvas.line(18 * mm, height - 15 * mm, width - 18 * mm, height - 15 * mm)
    if watermark:
        canvas.saveState()
        canvas.setFillColor(colors.Color(0.75, 0.75, 0.75, alpha=0.28))
        canvas.setFont("Helvetica-Bold", 54)
        canvas.translate(width / 2, height / 2)
        canvas.rotate(35)
        canvas.drawCentredString(0, 0, "DRAFT")
        canvas.restoreState()
    canvas.restoreState()


def _build_variable_pdf(state: dict[str, Any], section: str, watermark: bool, cjk_font: str, italic_font: str) -> bytes:
    _register_fonts(cjk_font, italic_font)
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm, topMargin=22 * mm, bottomMargin=18 * mm, title=f"Contract {state['contract_number']}")
    styles = getSampleStyleSheet()
    title = ParagraphStyle("ContractTitle", parent=styles["Title"], fontName="ContractCJK", alignment=TA_CENTER, fontSize=18, leading=25)
    body = ParagraphStyle("ContractBody", parent=styles["BodyText"], fontName="ContractCJK", fontSize=9, leading=14, wordWrap="CJK")
    italic = ParagraphStyle("ContractItalic", parent=body, fontName="ContractCJKItalic")
    heading = ParagraphStyle("ContractHeading", parent=styles["Heading2"], fontName="ContractCJK", fontSize=13, leading=19)
    story = []
    contract = state["contract_number"]
    if section == "cover":
        story += [Spacer(1, 40 * mm), Paragraph("標準自選分包合同", title), Spacer(1, 8 * mm), Paragraph("分判商合約", title), Spacer(1, 25 * mm)]
        for label, value in (("合約編號", contract), ("項目", state.get("particulars_values", {}).get("1", "")), ("地盤", state.get("site_code", "")), ("分判商", state.get("subcontractor", "")), ("工程類別", state.get("work_category", ""))):
            story.append(Paragraph(f"{label}：<i>{escape(str(value)) if value else '____________________________'}</i>", body)); story.append(Spacer(1, 7 * mm))
        story += [Spacer(1, 25 * mm), Paragraph("Draft 24/1/2013", body)]
    elif section == "particulars":
        values = state.get("particulars_values", {})
        story.append(Paragraph("Particulars of Agreement 協議特定事項", title)); story.append(Spacer(1, 5 * mm))
        for field in PARTICULARS_SCHEMA:
            value = values.get(str(field.item))
            if field.value_type == "money" and value not in (None, ""):
                from decimal import Decimal
                amount = Decimal(str(value))
                value = f"{'−' if amount < 0 else ''}HK${abs(amount):,.2f}"
            if field.item in {17, 36}:
                all_options = ("總價承包", "重新計量", "純單價承包") if field.item == 17 else ("Yes 是", "No 否")
                if value in (None, ""):
                    value = "　／　".join(all_options)
                else:
                    value = "　／　".join((f"<i>{option}</i>" if option == value else f"<strike>{option}</strike>") for option in all_options)
            display = f"<i>{value}</i>" if value not in (None, "") and field.item != 17 else "______________________________"
            if value not in (None, "") and field.item not in {17, 36}:
                display = f"<i>{escape(str(value))}</i>"
            content = f"<b>Item {field.item}. {field.name_zh}</b><br/>{display}"
            story.append(Paragraph(content, body)); story.append(Spacer(1, 2 * mm))
    elif section == "attestation":
        story.append(Paragraph("Attestation 簽認", title)); story.append(Spacer(1, 10 * mm))
        for label, value in (("上家承包商", state.get("company_name", "")), ("分判商", state.get("subcontractor", "")), ("簽署代表", ""), ("見證人", ""), ("簽署日期", "")):
            story.append(Paragraph(f"{label}：<i>{escape(str(value))}</i>" if value else f"{label}：____________________________", body)); story.append(Spacer(1, 12 * mm))
        story.append(Paragraph("簽署：____________________________　　公司印章：________________", body))
    elif section == "appendix":
        story.append(Paragraph("Appendix A 保險資料", title)); story.append(Spacer(1, 8 * mm))
        insurance = state.get("appendix_a", {})
        story.append(Paragraph("工程一切險及第三者責任險保險單或保險擇要", heading))
        fields = (
            ("policy_attached", "1. 保險單或保險擇要後附於此（是／否）"),
            ("policy_tender_reference", "2. 保險單或保險擇要等同招標文件／投標來往函件（部分及條款）"),
            ("synopsis_description", "3. 保險擇要如下所述"),
            ("professional_fees_percent", "(a) 重建時顧問費百分率（不低於）"),
            ("debris_removal_amount", "(b) 殘礫清理保額（不低於）"),
            ("escalation_percent", "(c) 工程費上漲百分率（不低於）"),
            ("material_damage_excess_general", "(d)(1) 物質損害：一般免賠額"),
            ("material_damage_excess_site_works", "(d)(2) 棚架、模板、圍幕、圍欄及圍街板損失免賠額"),
            ("material_damage_excess_water", "(d)(3) 因水造成被保險財產損失免賠額"),
            ("third_party_limit_general", "(e)(1) 第三者責任：一般每次事故賠償限額（不低於）"),
            ("third_party_limit_subsidence", "(e)(2) 沉降、倒塌、震動或支撐減弱／移除責任限額"),
            ("third_party_limit_principals_property", "(e)(3) 委託方財產責任限額"),
            ("third_party_excess_general", "(f)(1) 第三者責任：一般免賠額"),
            ("third_party_excess_subsidence", "(f)(2) 沉降、倒塌、震動或支撐減弱／移除免賠額"),
            ("third_party_excess_principals_property", "(f)(3) 委託方財產損失免賠額"),
            ("third_party_excess_water", "(f)(4) 因水造成損失免賠額"),
            ("third_party_excess_underground_services", "(f)(5) 現存地下管線損失免賠額"),
            ("third_party_excess_cables", "(f)(6) 充油／光纖／4,000 對或以上電話電纜損失免賠額"),
        )
        for key, label in fields:
            value = insurance.get(key, "")
            story.append(Paragraph(f"{label}：<i>{escape(str(value))}</i>" if value not in (None, "") else f"{label}：____________________________", body))
            story.append(Spacer(1, 3 * mm))
    from reportlab.pdfgen.canvas import Canvas
    class InvariantCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            kwargs["invariant"] = 1
            super().__init__(*args, **kwargs)
    doc.build(story, onFirstPage=lambda c, d: _header(c, d, contract, watermark), onLaterPages=lambda c, d: _header(c, d, contract, watermark), canvasmaker=InvariantCanvas)
    return buffer.getvalue()


def render_contract_pdf(
    state: dict[str, Any], template_path: str | Path, output_dir: str | Path,
    *, watermark: bool, expected_template_sha256: str = TEMPLATE_SHA256,
    cjk_font: str = DEFAULT_CJK_FONT, italic_font: str = DEFAULT_ITALIC_FONT,
) -> tuple[str, str, Path]:
    template_path = Path(template_path)
    if not template_path.is_file():
        raise FileNotFoundError(f"Contract template not found: {template_path}")
    actual_hash = sha256_file(template_path)
    if actual_hash.lower() != expected_template_sha256.lower():
        raise ValueError("Template PDF SHA-256 does not match the locked version")
    template = PdfReader(str(template_path))
    if len(template.pages) < 76:
        raise ValueError("Template PDF has fewer than 76 pages")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    kind = "draft" if watermark else "final"
    filename = f"{state['contract_number']}-v{state.get('draft_version', 1)}-{kind}.pdf"
    temp_writer = PdfWriter()
    replacement_groups = [
        (0, "cover"), (6, "attestation"), (7, "particulars"), (74, "appendix"),
    ]
    generated: dict[str, PdfReader] = {}
    for _, section in replacement_groups:
        data = _build_variable_pdf(state, section, watermark, cjk_font, italic_font)
        generated[section] = PdfReader(BytesIO(data))
    replaced = {0: "cover", 6: "attestation", 7: "particulars", 74: "appendix"}
    for index, page in enumerate(template.pages):
        if index in replaced:
            section_reader = generated[replaced[index]]
            for replacement_page in section_reader.pages:
                temp_writer.add_page(replacement_page)
            if index == 7:
                # Skip original Particulars pages 9–17; section pages are replaced as one variable block.
                continue
            if index == 74:
                # Skip original Appendix A's second page.
                continue
            continue
        if 8 <= index <= 16 or index == 75:
            continue
        overlay = PdfReader(BytesIO(_header_overlay(state["contract_number"], page.mediabox.width, page.mediabox.height, watermark))).pages[0]
        temp_writer.add_page(page)
        temp_writer.pages[-1].merge_page(overlay)
    temp_writer.add_metadata({"/Title": f"Contract {state['contract_number']} {kind}", "/Author": "Contract Agent", "/Producer": "ReportLab and pypdf"})
    out = output_dir / filename
    with out.open("wb") as file:
        temp_writer.write(file)
    return filename, sha256_file(out), out


def _header_overlay(contract_number: str, width: float, height: float, watermark: bool = False) -> bytes:
    _register_fonts()
    buffer = BytesIO()
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(buffer, pagesize=(float(width), float(height)), invariant=1)
    c.setFont("ContractCJK", 8)
    c.drawString(18 * mm, float(height) - 12 * mm, f"合約編號：{contract_number}")
    c.setStrokeColor(colors.grey)
    c.line(18 * mm, float(height) - 15 * mm, float(width) - 18 * mm, float(height) - 15 * mm)
    if watermark:
        c.saveState()
        c.setFillColor(colors.Color(0.75, 0.75, 0.75, alpha=0.28))
        c.setFont("Helvetica-Bold", 54)
        c.translate(float(width) / 2, float(height) / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "DRAFT")
        c.restoreState()
    c.save()
    return buffer.getvalue()
