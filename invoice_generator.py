#!/usr/bin/env python3
"""
invoice_generator.py
Generate a professional single-page PDF invoice from external JSON data.

Usage
-----
    python invoice_generator.py                 # uses example.json → invoices/invoice_<timestamp>.pdf
    python invoice_generator.py data.json       # custom data      → invoices/invoice_<timestamp>.pdf
    python invoice_generator.py data.json my.pdf
"""

import json
import os
import sys
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
    Image,
)

# ─────────────────────────────────────────────────────────────────────────────
# 1. STYLE DEFINITIONS
# ─────────────────────────────────────────────────────────────────────────────

def build_styles():
    base = getSampleStyleSheet()
    base["Normal"].spaceAfter = 6

    styles = {
        "title": ParagraphStyle(
            "title",
            parent=base["Heading1"],
            fontSize=20,
            leading=24,
            alignment=1,
            spaceAfter=12,
            textColor=colors.HexColor("#1f1f1f"),
        ),
        "heading": ParagraphStyle(
            "heading",
            parent=base["Heading3"],
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#444444"),
            spaceBefore=12,
            spaceAfter=4,
        ),
        "subheading": ParagraphStyle(
            "subheading",
            parent=base["Heading4"],
            fontSize=10,
            leading=12,
            textColor=colors.HexColor("#444444"),
            spaceBefore=8,
            spaceAfter=2,
        ),
        "label": ParagraphStyle(
            "label",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=12,
            textColor=colors.HexColor("#777777"),
        ),
        "value": ParagraphStyle(
            "value", parent=base["Normal"], fontSize=10, leading=12
        ),
        "table_header": ParagraphStyle(
            "table_header",
            parent=base["Normal"],
            fontSize=10,
            leading=12,
            textColor=colors.white,
            alignment=1,
        ),
        "table_cell": ParagraphStyle(
            "table_cell", parent=base["Normal"], fontSize=10, leading=12
        ),
        "total": ParagraphStyle(
            "total",
            parent=base["Heading2"],
            fontSize=12,
            leading=14,
            textColor=colors.HexColor("#1f1f1f"),
        ),
        "terms": ParagraphStyle(
            "terms",
            parent=base["Normal"],
            fontSize=9,
            leading=11,
            textColor=colors.HexColor("#555555"),
        ),
    }
    return styles


def P(text: str, style: ParagraphStyle) -> Paragraph:
    """Paragraph helper: converts newlines to <br/> for ReportLab."""
    return Paragraph(text.replace("\n", "<br/>") if text else "", style)


# ─────────────────────────────────────────────────────────────────────────────
# 2. DOCUMENT CONSTRUCTION
# ─────────────────────────────────────────────────────────────────────────────

def generate_invoice(data: dict, filename: str, page_size=A4) -> None:
    styles = build_styles()

    doc = SimpleDocTemplate(
        filename,
        pagesize=page_size,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )
    story = []

    # ── Title & logo ────────────────────────────────────────────────────────
    logo_path = data.get("logo_path")
    if logo_path and os.path.isfile(logo_path):
        logo = Image(logo_path, width=28 * mm, height=28 * mm)
        story.append(
            Table(
                [[logo, P("INVOICE", styles["title"])]],
                colWidths=[30 * mm, doc.width - 30 * mm],
                style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE")],
            )
        )
    else:
        story.append(P("INVOICE", styles["title"]))

    story.append(
        HRFlowable(color="#1f1f1f", thickness=0.7, spaceBefore=4, spaceAfter=12)
    )

    # ── Invoice meta ────────────────────────────────────────────────────────
    story.append(
        Table(
            [
                [
                    P("Invoice&nbsp;Date:", styles["label"]),
                    P(data["invoice_date"], styles["value"]),
                    P("Invoice&nbsp;#:", styles["label"]),
                    P(data["invoice_number"], styles["value"]),
                ]
            ],
            colWidths=[28 * mm, 50 * mm, 25 * mm, 55 * mm],
        )
    )

    # ── Parties ─────────────────────────────────────────────────────────────
    story.extend(
        [
            Spacer(1, 6),
            Table(
                [
                    [
                        P("Bill To (Client)", styles["heading"]),
                        P("From (Contractor)", styles["heading"]),
                    ],
                    [
                        P(
                            f'{data["client"]["name"]}<br/>{data["client"]["extra"]}',
                            styles["value"],
                        ),
                        P(
                            f'{data["contractor"]["name"]}<br/>{data["contractor"]["extra"]}',
                            styles["value"],
                        ),
                    ],
                ],
                colWidths=[85 * mm, 85 * mm],
                style=[("VALIGN", (0, 1), (-1, -1), "TOP")],
            ),
        ]
    )

    # ── Line items ──────────────────────────────────────────────────────────
    story.extend(
        [
            Spacer(1, 12),
            Table(
                [
                    [
                        P("Description", styles["table_header"]),
                        P("Amount (USD)", styles["table_header"]),
                    ]
                ]
                + [
                    [
                        P(s["description"], styles["table_cell"]),
                        P(f'${s["amount"]:,.2f}', styles["table_cell"]),
                    ]
                    for s in data["services"]
                ],
                colWidths=[110 * mm, 60 * mm],
                style=[
                    ("BACKGROUND", (0, 0), (-1, 0), "#1f1f1f"),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ALIGN", (1, 1), (1, -1), "RIGHT"),
                    ("INNERGRID", (0, 0), (-1, -1), 0.3, "#999999"),
                    ("BOX", (0, 0), (-1, -1), 0.4, "#999999"),
                ],
            ),
        ]
    )

    # ── Total ───────────────────────────────────────────────────────────────
    total = sum(s["amount"] for s in data["services"])
    story.extend(
        [
            Spacer(1, 6),
            Table(
                [[P("Total Due:", styles["total"]), P(f'${total:,.2f}', styles["total"])]],
                colWidths=[110 * mm, 60 * mm],
                style=[
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                    ("LINEABOVE", (0, 0), (-1, 0), 0.8, "#1f1f1f"),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.8, "#1f1f1f"),
                ],
            ),
        ]
    )

    # ── Payment terms ───────────────────────────────────────────────────────
    story.extend([Spacer(1, 18), P(data["payment_terms"], styles["terms"])])

    # ── Banking block ───────────────────────────────────────────────────────
    wt = data.get("wire_transfer")
    if wt:
        story.extend([
            Spacer(1, 12),
            P("Wire-Transfer / SWIFT Instructions", styles["heading"]),
        ])

        bank_rows = [
            ("Owner Type:", wt["owner_type"]),
            ("Legal Business Name:", wt["legal_name"]),
            (
                "Address:",
                f'{wt["street"]}, {wt["city"]} – {wt["state"]}, {wt["zip"]}, {wt["country"]}',
            ),
            (
                "FIELD 56A – Intermediary Bank:",
                f'{wt["bank"]["intermediary"]["name"]}<br/>SWIFT {wt["bank"]["intermediary"]["swift"]}<br/>ABA {wt["bank"]["intermediary"]["routing"]}',
            ),
            (
                "FIELD 57A – Final Bank:",
                f'{wt["bank"]["final"]["name"]}<br/>SWIFT {wt["bank"]["final"]["swift"]}<br/>Acct# {wt["bank"]["final"]["account_number"]}',
            ),
            (
                "FIELD 59 – Beneficiary / IBAN:",
                f'{wt["bank"]["beneficiary"]["name"]}<br/>IBAN {wt["bank"]["beneficiary"]["iban"]}',
            ),
            ("FIELD 70 – Reference (CNPJ):", wt["cnpj"]),
        ]

        story.append(
            Table(
                [[P(lbl, styles["label"]), P(val, styles["value"])] for lbl, val in bank_rows],
                colWidths=[60 * mm, doc.width - 60 * mm],
                style=[
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (0, 0), (0, -1), "RIGHT"),
                    ("TEXTCOLOR", (0, 0), (0, -1), "#777777"),
                ],
            )
        )

        settlement_txt = wt.get("settlement_text")
        if settlement_txt:
            story.extend(
                [
                    P("Standard Settlement Instructions", styles["subheading"]),
                    P(settlement_txt, styles["value"]),
                ]
            )

    # ── Build document ─────────────────────────────────────────────────────-
    doc.build(story)


# ─────────────────────────────────────────────────────────────────────────────
# 3. CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    json_path = sys.argv[1] if len(sys.argv) > 1 else "example.json"
    out_arg = (
        sys.argv[2] if len(sys.argv) > 2 else f"invoice_{datetime.now():%Y%m%d_%H%M%S}.pdf"
    )

    if not os.path.isfile(json_path):
        sys.exit(f"JSON file not found: {json_path}")

    os.makedirs("invoices", exist_ok=True)
    output_pdf = os.path.join("invoices", os.path.basename(out_arg))

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    page_sz = letter if data.get("page_size", "A4").lower() == "letter" else A4

    generate_invoice(data, output_pdf, page_size=page_sz)
    print("Invoice generated ➜", output_pdf)
