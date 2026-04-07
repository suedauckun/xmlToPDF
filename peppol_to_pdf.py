#!/usr/bin/env python3

import sys
import os
import argparse
from lxml import etree
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)
from reportlab.lib.enums import TA_RIGHT, TA_CENTER


# ── Peppol XML Namespaces ──────────────────────────────────────────────────────
NS = {
    "ubl":  "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac":  "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc":  "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}

# ── Colour Palette ─────────────────────────────────────────────────────────────
BRAND_DARK  = colors.HexColor("#1A2E4A")
BRAND_MID   = colors.HexColor("#2A5C8F")
BRAND_LIGHT = colors.HexColor("#E8F0FA")
GREY_DARK   = colors.HexColor("#4A4A4A")
GREY_MID    = colors.HexColor("#7A7A7A")
GREY_LIGHT  = colors.HexColor("#F5F5F5")
WHITE       = colors.white
BLACK       = colors.black

PAGE_W, _ = A4
MARGIN = 18 * mm


# ── Helpers ────────────────────────────────────────────────────────────────────

def xpath_text(node, path, ns=NS, default=""):
    result = node.xpath(path, namespaces=ns)
    if result:
        v = result[0]
        return (v.text if hasattr(v, "text") else str(v) or "").strip()
    return default


def fmt_date(raw: str) -> str:
    if not raw:
        return ""
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").strftime("%d %B %Y")
    except ValueError:
        return raw


def fmt_money(raw: str, currency: str = "") -> str:
    if not raw:
        return ""
    try:
        formatted = f"{float(raw):,.2f}"
        return f"{formatted} {currency}".strip() if currency else formatted
    except (ValueError, TypeError):
        return raw


def invoice_type_label(code: str) -> str:
    labels = {
        "380": "Commercial Invoice", "381": "Credit Note",
        "383": "Debit Note", "386": "Prepayment Invoice", "384": "Corrected Invoice",
    }
    return labels.get(code, f"Invoice (type {code})")


def payment_means_label(code: str) -> str:
    labels = {
        "10": "Cash", "20": "Cheque", "30": "Bank Transfer (Credit Transfer)",
        "42": "Bank Account", "48": "Bank Card", "49": "Direct Debit",
        "57": "Standing Order", "58": "SEPA Credit Transfer", "97": "Clearing",
    }
    return labels.get(code, code)


# ── XML Parsing ────────────────────────────────────────────────────────────────

def _parse_party(node) -> dict:
    return {
        "name":       xpath_text(node, "cac:PartyName/cbc:Name"),
        "legal":      xpath_text(node, "cac:PartyLegalEntity/cbc:RegistrationName"),
        "company_id": xpath_text(node, "cac:PartyLegalEntity/cbc:CompanyID"),
        "vat":        xpath_text(node, "cac:PartyTaxScheme/cbc:CompanyID"),
        "street":     xpath_text(node, "cac:PostalAddress/cbc:StreetName"),
        "street2":    xpath_text(node, "cac:PostalAddress/cbc:AdditionalStreetName"),
        "city":       xpath_text(node, "cac:PostalAddress/cbc:CityName"),
        "zip":        xpath_text(node, "cac:PostalAddress/cbc:PostalZone"),
        "country":    xpath_text(node, "cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
        "contact":    xpath_text(node, "cac:Contact/cbc:Name"),
        "phone":      xpath_text(node, "cac:Contact/cbc:Telephone"),
        "email":      xpath_text(node, "cac:Contact/cbc:ElectronicMail"),
        "endpoint":   xpath_text(node, "cbc:EndpointID"),
    }


def parse_invoice(xml_path: str) -> dict:
    root = etree.parse(xml_path).getroot()
    currency = xpath_text(root, "//cbc:DocumentCurrencyCode")

    sup_nodes = root.xpath("//cac:AccountingSupplierParty/cac:Party", namespaces=NS)
    cust_nodes = root.xpath("//cac:AccountingCustomerParty/cac:Party", namespaces=NS)
    pm_nodes = root.xpath("//cac:PaymentMeans", namespaces=NS)
    lmt_nodes = root.xpath("//cac:LegalMonetaryTotal", namespaces=NS)

    sup  = sup_nodes[0]  if sup_nodes  else root
    cust = cust_nodes[0] if cust_nodes else root
    pm   = pm_nodes[0]   if pm_nodes   else root
    lmt  = lmt_nodes[0]  if lmt_nodes  else root

    invoice = {
        "id":           xpath_text(root, "//cbc:ID"),
        "type_code":    xpath_text(root, "//cbc:InvoiceTypeCode"),
        "issue_date":   fmt_date(xpath_text(root, "//cbc:IssueDate")),
        "due_date":     fmt_date(xpath_text(root, "//cbc:DueDate")),
        "currency":     currency,
        "note":         xpath_text(root, "//cbc:Note"),
        "buyer_ref":    xpath_text(root, "//cbc:BuyerReference"),
        "order_ref":    xpath_text(root, "//cac:OrderReference/cbc:ID"),
        "supplier":     _parse_party(sup),
        "customer":     _parse_party(cust),
        "payment": {
            "code":       xpath_text(pm, "cbc:PaymentMeansCode"),
            "payment_id": xpath_text(pm, "cbc:PaymentID"),
            "iban":       xpath_text(pm, "cac:PayeeFinancialAccount/cbc:ID"),
            "bank_name":  xpath_text(pm, "cac:PayeeFinancialAccount/cbc:Name"),
            "bic":        xpath_text(pm, "cac:PayeeFinancialAccount/cac:FinancialInstitutionBranch/cbc:ID"),
        },
        "payment_terms": xpath_text(root, "//cac:PaymentTerms/cbc:Note"),
        "totals": {
            "line_extension": fmt_money(xpath_text(lmt, "cbc:LineExtensionAmount"), currency),
            "allowance":      fmt_money(xpath_text(lmt, "cbc:AllowanceTotalAmount"), currency),
            "charges":        fmt_money(xpath_text(lmt, "cbc:ChargeTotalAmount"), currency),
            "prepaid":        fmt_money(xpath_text(lmt, "cbc:PrepaidAmount"), currency),
            "payable":        fmt_money(xpath_text(lmt, "cbc:PayableAmount"), currency),
        },
        "tax_total": fmt_money(xpath_text(root, "//cac:TaxTotal/cbc:TaxAmount"), currency),
        "tax_subtotals": [],
        "lines": [],
    }

    for ts in root.xpath("//cac:TaxTotal/cac:TaxSubtotal", namespaces=NS):
        invoice["tax_subtotals"].append({
            "taxable":  fmt_money(xpath_text(ts, "cbc:TaxableAmount"), currency),
            "tax":      fmt_money(xpath_text(ts, "cbc:TaxAmount"), currency),
            "category": xpath_text(ts, "cac:TaxCategory/cbc:ID"),
            "percent":  xpath_text(ts, "cac:TaxCategory/cbc:Percent"),
        })

    for line in root.xpath("//cac:InvoiceLine", namespaces=NS):
        qty_raw = xpath_text(line, "cbc:InvoicedQuantity")
        qty_unit = line.xpath("cbc:InvoicedQuantity/@unitCode", namespaces=NS)
        try:
            qty_display = f"{float(qty_raw):g}"
        except (ValueError, TypeError):
            qty_display = qty_raw
        invoice["lines"].append({
            "id":          xpath_text(line, "cbc:ID"),
            "name":        xpath_text(line, "cac:Item/cbc:Name"),
            "description": xpath_text(line, "cac:Item/cbc:Description"),
            "qty":         qty_display,
            "unit":        qty_unit[0] if qty_unit else "",
            "unit_price":  fmt_money(xpath_text(line, "cac:Price/cbc:PriceAmount"), currency),
            "total":       fmt_money(xpath_text(line, "cbc:LineExtensionAmount"), currency),
            "vat_cat":     xpath_text(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:ID"),
            "vat_pct":     xpath_text(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"),
        })

    return invoice


# ── PDF Styles ─────────────────────────────────────────────────────────────────

def make_styles() -> dict:
    return {
        "h1": ParagraphStyle("h1",
            fontName="Helvetica-Bold", fontSize=22,
            textColor=WHITE, leading=26, spaceAfter=0),
        "section": ParagraphStyle("section",
            fontName="Helvetica-Bold", fontSize=9,
            textColor=BRAND_MID, leading=12, spaceAfter=4, spaceBefore=10),
        "value": ParagraphStyle("value",
            fontName="Helvetica", fontSize=9,
            textColor=BLACK, leading=12),
        "small": ParagraphStyle("small",
            fontName="Helvetica", fontSize=7.5,
            textColor=GREY_MID, leading=10),
        "note": ParagraphStyle("note",
            fontName="Helvetica-Oblique", fontSize=8.5,
            textColor=GREY_DARK, leading=12),
        "footer": ParagraphStyle("footer",
            fontName="Helvetica", fontSize=7,
            textColor=GREY_MID, alignment=TA_CENTER),
        "th": ParagraphStyle("th",
            fontName="Helvetica-Bold", fontSize=8, textColor=WHITE),
        "th_r": ParagraphStyle("th_r",
            fontName="Helvetica-Bold", fontSize=8,
            textColor=WHITE, alignment=TA_RIGHT),
        "td": ParagraphStyle("td",
            fontName="Helvetica", fontSize=8.5,
            textColor=BLACK, leading=11),
        "td_r": ParagraphStyle("td_r",
            fontName="Helvetica", fontSize=8.5,
            textColor=BLACK, alignment=TA_RIGHT),
        "td_small": ParagraphStyle("td_small",
            fontName="Helvetica", fontSize=7.5,
            textColor=GREY_MID, leading=10),
        "total_label": ParagraphStyle("total_label",
            fontName="Helvetica", fontSize=9,
            textColor=GREY_DARK, alignment=TA_RIGHT),
        "total_value": ParagraphStyle("total_value",
            fontName="Helvetica", fontSize=9,
            textColor=BLACK, alignment=TA_RIGHT),
        "grand_label": ParagraphStyle("grand_label",
            fontName="Helvetica-Bold", fontSize=11,
            textColor=WHITE, alignment=TA_RIGHT),
        "grand_value": ParagraphStyle("grand_value",
            fontName="Helvetica-Bold", fontSize=11,
            textColor=WHITE, alignment=TA_RIGHT),
    }


# ── Reusable PDF building blocks ───────────────────────────────────────────────

def _zero_padding_style():
    return TableStyle([
        ("TOPPADDING",    (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("LEFTPADDING",   (0, 0), (-1, -1), 0),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 0),
    ])


def address_lines(party: dict) -> list:
    lines = []
    if party["street"]:
        lines.append(party["street"])
    if party["street2"]:
        lines.append(party["street2"])
    city_line = " ".join(filter(None, [party["zip"], party["city"]]))
    if city_line:
        lines.append(city_line)
    if party["country"]:
        lines.append(party["country"])
    return lines


def party_block(party: dict, title: str, S: dict) -> list:
    items = [Paragraph(title.upper(), S["section"])]
    items.append(Paragraph(
        f'<font size="11"><b>{party["name"] or party["legal"]}</b></font>', S["value"]))
    for line in address_lines(party):
        items.append(Paragraph(line, S["value"]))
    if party["vat"]:
        items.append(Spacer(1, 2))
        items.append(Paragraph(f'<b>VAT:</b> {party["vat"]}', S["small"]))
    if party["company_id"]:
        items.append(Paragraph(f'<b>Reg:</b> {party["company_id"]}', S["small"]))
    if party["contact"]:
        items.append(Spacer(1, 2))
        items.append(Paragraph(f'<b>Contact:</b> {party["contact"]}', S["small"]))
    if party["phone"]:
        items.append(Paragraph(f'<b>Phone:</b> {party["phone"]}', S["small"]))
    if party["email"]:
        items.append(Paragraph(f'<b>Email:</b> {party["email"]}', S["small"]))
    return items


def tot_row(lbl: str, val: str, bold: bool = False) -> list:
    font = "Helvetica-Bold" if bold else "Helvetica"
    ls = ParagraphStyle("tl", fontName=font, fontSize=9,
                         textColor=GREY_DARK, alignment=TA_RIGHT)
    vs = ParagraphStyle("tv", fontName=font, fontSize=9,
                         textColor=BLACK, alignment=TA_RIGHT)
    return [Paragraph(lbl, ls), Paragraph(val, vs)]


# ── PDF Section Builders ───────────────────────────────────────────────────────

def _build_header_section(invoice: dict, S: dict, W: float) -> list:
    story = []
    inv_label = invoice_type_label(invoice["type_code"])
    header_tbl = Table(
        [[Paragraph(inv_label, S["h1"]), Paragraph(f"# {invoice['id']}", S["h1"])]],
        colWidths=[W * 0.6, W * 0.4],
    )
    header_tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, -1), BRAND_DARK),
        ("ALIGN",        (1, 0), (1,  0),  "RIGHT"),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 14),
        ("LEFTPADDING",  (0, 0), (0,  0),  14),
        ("RIGHTPADDING", (-1,0), (-1, -1), 14),
    ]))
    story.append(header_tbl)
    story.append(Spacer(1, 1 * mm))

    sub_items = [f"<b>Issue Date:</b> {invoice['issue_date']}"]
    if invoice["due_date"]:
        sub_items.append(f"<b>Due Date:</b> {invoice['due_date']}")
    sub_items.append(f"<b>Currency:</b> {invoice['currency']}")
    if invoice["buyer_ref"]:
        sub_items.append(f"<b>Buyer Ref:</b> {invoice['buyer_ref']}")

    sub_style = ParagraphStyle("sub", fontName="Helvetica", fontSize=8.5,
                                textColor=BRAND_DARK, leading=12)
    sub_tbl = Table(
        [[Paragraph("&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;".join(sub_items), sub_style)]],
        colWidths=[W],
    )
    sub_tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, -1), BRAND_LIGHT),
        ("TOPPADDING",   (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 7),
        ("LEFTPADDING",  (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
    ]))
    story.append(sub_tbl)
    story.append(Spacer(1, 6 * mm))
    return story


def _build_parties_section(invoice: dict, S: dict, W: float) -> list:
    sup_block  = party_block(invoice["supplier"], "From (Supplier)", S)
    cust_block = party_block(invoice["customer"], "To (Customer)",   S)

    # Pad to equal height
    max_rows = max(len(sup_block), len(cust_block))
    sup_block  += [Paragraph("", S["value"])] * (max_rows - len(sup_block))
    cust_block += [Paragraph("", S["value"])] * (max_rows - len(cust_block))

    sup_inner  = Table([[item] for item in sup_block],  colWidths=[W / 2 - 5])
    cust_inner = Table([[item] for item in cust_block], colWidths=[W / 2 - 5])
    for t in (sup_inner, cust_inner):
        t.setStyle(_zero_padding_style())

    outer = Table([[sup_inner, cust_inner]], colWidths=[W / 2, W / 2])
    outer.setStyle(TableStyle([
        ("VALIGN",       (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",  (0, 0), (0,  0),  12),
        ("RIGHTPADDING", (0, 0), (0,  0),  12),
        ("LEFTPADDING",  (1, 0), (1,  0),  12),
        ("RIGHTPADDING", (1, 0), (1,  0),  12),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("LINEAFTER",    (0, 0), (0, -1),  0.5, colors.HexColor("#DDDDDD")),
        ("BOX",          (0, 0), (-1, -1), 0.5, colors.HexColor("#DDDDDD")),
        ("BACKGROUND",   (0, 0), (-1, -1), GREY_LIGHT),
    ]))
    return [outer, Spacer(1, 6 * mm)]


def _build_lines_section(invoice: dict, S: dict, W: float) -> list:
    CW = [8*mm, W - 8*mm - 18*mm - 12*mm - 28*mm - 14*mm - 28*mm,
          18*mm, 12*mm, 28*mm, 14*mm, 28*mm]

    rows = [[
        Paragraph("#",                S["th"]),
        Paragraph("Item / Description", S["th"]),
        Paragraph("Qty",              S["th_r"]),
        Paragraph("Unit",             S["th"]),
        Paragraph("Unit Price",       S["th_r"]),
        Paragraph("VAT %",            S["th_r"]),
        Paragraph("Amount",           S["th_r"]),
    ]]

    for ln in invoice["lines"]:
        name_cell = [Paragraph(f'<b>{ln["name"]}</b>', S["td"])]
        if ln["description"] and ln["description"] != ln["name"]:
            name_cell.append(Paragraph(ln["description"], S["td_small"]))
        vat_display = f'{ln["vat_pct"]}%' if ln["vat_pct"] else ln["vat_cat"]
        rows.append([
            Paragraph(ln["id"],         S["td"]),
            name_cell,
            Paragraph(ln["qty"],        S["td_r"]),
            Paragraph(ln["unit"],       S["td"]),
            Paragraph(ln["unit_price"], S["td_r"]),
            Paragraph(vat_display,      S["td_r"]),
            Paragraph(ln["total"],      S["td_r"]),
        ])

    row_bg = [
        ("BACKGROUND", (0, i), (-1, i), BRAND_LIGHT if i % 2 == 0 else WHITE)
        for i in range(1, len(rows))
    ]
    tbl = Table(rows, colWidths=CW, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0),  BRAND_MID),
        ("TOPPADDING",   (0, 0), (-1, 0),  7),
        ("BOTTOMPADDING",(0, 0), (-1, 0),  7),
        ("TOPPADDING",   (0, 1), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 1), (-1, -1), 5),
        ("VALIGN",       (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",  (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW",    (0, 0), (-1, -1), 0.3, colors.HexColor("#DDDDDD")),
        ("BOX",          (0, 0), (-1, -1), 0.5, colors.HexColor("#AAAAAA")),
    ] + row_bg))

    return [
        Paragraph("INVOICE LINES", S["section"]),
        Spacer(1, 1 * mm),
        tbl,
        Spacer(1, 5 * mm),
    ]


def _build_bottom_section(invoice: dict, S: dict, W: float) -> list:
    pay = invoice["payment"]
    tot = invoice["totals"]

    # Payment block
    pay_items = [Paragraph("PAYMENT INFORMATION", S["section"])]
    pm_label = payment_means_label(pay["code"])
    if pm_label:
        pay_items.append(Paragraph(f'<b>Method:</b> {pm_label}', S["value"]))
    for key, label in [("iban", "IBAN"), ("bic", "BIC/SWIFT"), ("bank_name", "Account Name"), ("payment_id", "Payment Reference")]:
        if pay[key]:
            pay_items.append(Paragraph(f'<b>{label}:</b> {pay[key]}', S["value"]))
    if invoice["payment_terms"]:
        pay_items.append(Spacer(1, 3))
        pay_items.append(Paragraph(f'<b>Terms:</b> {invoice["payment_terms"]}', S["small"]))

    pay_inner = Table([[r] for r in pay_items], colWidths=[W * 0.5 - 10])
    pay_inner.setStyle(_zero_padding_style())

    # Totals block
    total_rows = []
    if tot["line_extension"]:
        total_rows.append(tot_row("Subtotal (excl. VAT)", tot["line_extension"]))
    if tot["allowance"]:
        total_rows.append(tot_row("Allowances", f'- {tot["allowance"]}'))
    if tot["charges"]:
        total_rows.append(tot_row("Charges", tot["charges"]))
    for ts in invoice["tax_subtotals"]:
        pct = f' ({ts["percent"]}%)' if ts["percent"] else ""
        total_rows.append(tot_row(f'VAT {ts["category"]}{pct}', ts["tax"]))
    if tot["prepaid"]:
        total_rows.append(tot_row("Prepaid", f'- {tot["prepaid"]}'))

    grand_row = [
        Paragraph("TOTAL DUE", S["grand_label"]),
        Paragraph(tot["payable"], S["grand_value"]),
    ]
    grand_idx = len(total_rows)

    bg_styles = [
        ("BACKGROUND", (0, i), (-1, i), GREY_LIGHT if i % 2 == 0 else WHITE)
        for i in range(grand_idx)
    ]
    totals_tbl = Table(total_rows + [grand_row], colWidths=[W * 0.5 - 70, 60])
    totals_tbl.setStyle(TableStyle([
        ("TOPPADDING",    (0, 0),          (-1, -1),          4),
        ("BOTTOMPADDING", (0, 0),          (-1, -1),          4),
        ("LEFTPADDING",   (0, 0),          (-1, -1),          6),
        ("RIGHTPADDING",  (0, 0),          (-1, -1),          6),
        ("LINEABOVE",     (0, grand_idx),  (-1, grand_idx),   1, BRAND_DARK),
        ("BACKGROUND",    (0, grand_idx),  (-1, grand_idx),   BRAND_DARK),
        ("TOPPADDING",    (0, grand_idx),  (-1, grand_idx),   8),
        ("BOTTOMPADDING", (0, grand_idx),  (-1, grand_idx),   8),
        ("BOX",           (0, 0),          (-1, -1),          0.5, colors.HexColor("#AAAAAA")),
    ] + bg_styles))

    summary_inner = Table(
        [[Paragraph("SUMMARY", S["section"])], [totals_tbl]],
        colWidths=[W * 0.5 - 10],
    )
    summary_inner.setStyle(_zero_padding_style())

    outer = Table([[pay_inner, summary_inner]], colWidths=[W * 0.5, W * 0.5])
    outer.setStyle(TableStyle([
        ("VALIGN",      (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0,  0),  0),
        ("RIGHTPADDING",(0, 0), (0,  0),  10),
        ("LEFTPADDING", (1, 0), (1,  0),  10),
        ("RIGHTPADDING",(1, 0), (1,  0),  0),
    ]))
    return [outer, Spacer(1, 6 * mm)]


# ── PDF Builder ────────────────────────────────────────────────────────────────

def _build_story(invoice: dict) -> tuple:
    """Build the ReportLab story and return (story, doc_kwargs)."""
    S = make_styles()
    W = PAGE_W - 2 * MARGIN

    story = []
    story += _build_header_section(invoice, S, W)
    story += _build_parties_section(invoice, S, W)
    story += _build_lines_section(invoice, S, W)
    story += _build_bottom_section(invoice, S, W)

    if invoice["note"]:
        story += [
            HRFlowable(width=W, thickness=0.5, color=colors.HexColor("#DDDDDD")),
            Spacer(1, 3 * mm),
            Paragraph("NOTE", S["section"]),
            Paragraph(invoice["note"], S["note"]),
            Spacer(1, 4 * mm),
        ]

    footer_parts = [f"Invoice {invoice['id']}"]
    if invoice["supplier"]["name"]:
        footer_parts.append(invoice["supplier"]["name"])
    if invoice["supplier"]["vat"]:
        footer_parts.append(f'VAT: {invoice["supplier"]["vat"]}')

    story += [
        HRFlowable(width=W, thickness=0.5, color=colors.HexColor("#CCCCCC")),
        Spacer(1, 2 * mm),
        Paragraph("  ·  ".join(footer_parts), S["footer"]),
    ]

    doc_kwargs = dict(
        pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
        title=f"Invoice {invoice['id']}",
        author=invoice["supplier"]["name"],
        subject=invoice_type_label(invoice["type_code"]),
    )
    return story, doc_kwargs


def build_pdf(invoice: dict, output_path: str):
    story, doc_kwargs = _build_story(invoice)
    doc = SimpleDocTemplate(output_path, **doc_kwargs)
    doc.build(story)
    print(f"✓ PDF created: {output_path}")


def build_pdf_bytes(invoice: dict) -> bytes:
    """Generate PDF in memory and return raw bytes (for API use)."""
    from io import BytesIO
    buf = BytesIO()
    story, doc_kwargs = _build_story(invoice)
    doc = SimpleDocTemplate(buf, **doc_kwargs)
    doc.build(story)
    return buf.getvalue()


# ── CLI Entry Point ────────────────────────────────────────────────────────────

def resolve_output_path(xml_path: str, out_dir: str = None) -> str:
    base = os.path.splitext(os.path.basename(xml_path))[0] + ".pdf"
    folder = out_dir or os.path.join(os.path.dirname(xml_path), "xmlToPdf")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, base)


def process_file(xml_path: str, output_path: str = None):
    output_path = output_path or resolve_output_path(xml_path)
    try:
        print(f"Parsing: {xml_path}")
        invoice = parse_invoice(xml_path)
        print(f"Building PDF for invoice: {invoice['id']}")
        build_pdf(invoice, output_path)
    except etree.XMLSyntaxError as e:
        print(f"  XML parse error: {e}", file=sys.stderr)
    except Exception as e:
        print(f"  Error: {e}", file=sys.stderr)


def run_api(host: str = "0.0.0.0", port: int = 5000):
    try:
        from flask import Flask, request, Response, jsonify
        import requests as req_lib
    except ImportError as e:
        print(f"Missing dependency: {e}. Run: pip install flask requests", file=sys.stderr)
        sys.exit(1)

    GOTENBERG_URL = os.environ.get(
        "GOTENBERG_URL", "http://localhost:3000"
    ).rstrip("/")

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB

    def _xml_to_pdf_bytes(xml_bytes: bytes) -> bytes:
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tmp:
            tmp.write(xml_bytes)
            tmp_path = tmp.name
        try:
            return build_pdf_bytes(parse_invoice(tmp_path))
        finally:
            os.unlink(tmp_path)

    def _docx_to_pdf_bytes(docx_bytes: bytes, filename: str) -> bytes:
        resp = req_lib.post(
            f"{GOTENBERG_URL}/forms/libreoffice/convert",
            files={"files": (filename, docx_bytes)},
            timeout=60,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Gotenberg error {resp.status_code}: {resp.text[:200]}")
        return resp.content

    # ── POST /convert-xml ──────────────────────────────────────────────────────
    @app.route("/convert-xml", methods=["POST"])
    def convert_xml():
        if "file" in request.files:
            xml_bytes = request.files["file"].read()
        elif request.content_type and "xml" in request.content_type:
            xml_bytes = request.get_data()
        else:
            return jsonify({"error": "Send XML as multipart field 'file' or raw XML body"}), 400

        if not xml_bytes:
            return jsonify({"error": "Empty body"}), 400

        try:
            pdf_bytes = _xml_to_pdf_bytes(xml_bytes)
        except etree.XMLSyntaxError as e:
            return jsonify({"error": f"XML parse error: {e}"}), 422
        except Exception as e:
            return jsonify({"error": str(e)}), 500

        return Response(pdf_bytes, mimetype="application/pdf",
                        headers={"Content-Disposition": "attachment; filename=invoice.pdf"})

    # ── POST /convert-docx ─────────────────────────────────────────────────────
    @app.route("/convert-docx", methods=["POST"])
    def convert_docx():
        if "file" not in request.files:
            return jsonify({"error": "Send DOCX as multipart field 'file'"}), 400

        f = request.files["file"]
        docx_bytes = f.read()
        if not docx_bytes:
            return jsonify({"error": "Empty file"}), 400

        try:
            pdf_bytes = _docx_to_pdf_bytes(docx_bytes, f.filename or "document.docx")
        except Exception as e:
            return jsonify({"error": str(e)}), 500

        pdf_name = os.path.splitext(f.filename or "document")[0] + ".pdf"
        return Response(pdf_bytes, mimetype="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename={pdf_name}"})

    # ── GET /health ────────────────────────────────────────────────────────────
    @app.route("/health", methods=["GET"])
    def health():
        gotenberg_ok = False
        try:
            r = req_lib.get(f"{GOTENBERG_URL}/health", timeout=3)
            gotenberg_ok = r.status_code == 200
        except Exception:
            pass
        return jsonify({"status": "ok", "gotenberg": gotenberg_ok})

    print(f"API running on http://{host}:{port}")
    print(f"Gotenberg URL : {GOTENBERG_URL}")
    app.run(host=host, port=port)


def main():
    parser = argparse.ArgumentParser(
        description="Convert Peppol BIS Billing 3.0 XML invoice(s) to PDF."
    )
    subparsers = parser.add_subparsers(dest="command")

    # --- convert (default) ---
    conv = subparsers.add_parser("convert", help="Convert XML file(s) to PDF")
    conv.add_argument("input", help="XML file or folder containing XML files")
    conv.add_argument("--output", "-o", help="Output PDF path (single file only)")
    conv.add_argument("--out-dir", "-d", help="Output folder (default: xmlToPdf/ next to input)")

    # --- serve ---
    serve = subparsers.add_parser("serve", help="Run as HTTP API server")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=5000)

    # Support calling without subcommand: peppol_to_pdf.py invoice.xml
    args, _ = parser.parse_known_args()
    if args.command is None:
        args = parser.parse_args(["convert"] + sys.argv[1:])

    if args.command == "serve":
        run_api(host=args.host, port=args.port)
        return

    # convert
    if os.path.isdir(args.input):
        out_dir = args.out_dir or os.path.join(args.input, "xmlToPdf")
        xml_files = sorted(
            os.path.join(args.input, f)
            for f in os.listdir(args.input)
            if f.lower().endswith(".xml")
        )
        if not xml_files:
            print(f"No XML files found in: {args.input}", file=sys.stderr)
            sys.exit(1)
        print(f"Found {len(xml_files)} XML file(s) in {args.input}\n")
        for xml_path in xml_files:
            process_file(xml_path, resolve_output_path(xml_path, out_dir))
    elif os.path.isfile(args.input):
        process_file(args.input, args.output or resolve_output_path(args.input, args.out_dir))
    else:
        print(f"Error: Not a file or directory: {args.input}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
