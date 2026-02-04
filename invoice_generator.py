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
# 0. DATA VALIDATION
# ─────────────────────────────────────────────────────────────────────────────


class InvoiceValidationError(Exception):
    """Raised when invoice data is missing required fields."""

    pass


def validate_invoice_data(data: dict) -> None:
    """
    Validate that all required fields are present in the invoice data.

    Raises:
        InvoiceValidationError: If required fields are missing or invalid.
    """
    required_fields = [
        "invoice_date",
        "invoice_number",
        "client",
        "contractor",
        "services",
        "payment_terms",
    ]

    missing = [f for f in required_fields if f not in data]
    if missing:
        raise InvoiceValidationError(f"Missing required fields: {', '.join(missing)}")

    # Validate client
    if not isinstance(data.get("client"), dict):
        raise InvoiceValidationError("'client' must be an object")
    if "name" not in data["client"]:
        raise InvoiceValidationError("'client.name' is required")

    # Validate contractor
    if not isinstance(data.get("contractor"), dict):
        raise InvoiceValidationError("'contractor' must be an object")
    if "name" not in data["contractor"]:
        raise InvoiceValidationError("'contractor.name' is required")

    # Validate services
    if not isinstance(data.get("services"), list) or len(data["services"]) == 0:
        raise InvoiceValidationError("'services' must be a non-empty array")

    for i, service in enumerate(data["services"]):
        if not isinstance(service, dict):
            raise InvoiceValidationError(f"services[{i}] must be an object")
        if "description" not in service:
            raise InvoiceValidationError(f"services[{i}].description is required")
        if "amount" not in service:
            raise InvoiceValidationError(f"services[{i}].amount is required")
        if not isinstance(service["amount"], (int, float)):
            raise InvoiceValidationError(f"services[{i}].amount must be a number")

    # Validate wire_transfer if present
    wt = data.get("wire_transfer")
    if wt:
        wt_required = [
            "owner_type",
            "legal_name",
            "street",
            "city",
            "state",
            "zip",
            "country",
            "cnpj",
            "bank",
        ]
        wt_missing = [f for f in wt_required if f not in wt]
        if wt_missing:
            raise InvoiceValidationError(
                f"wire_transfer missing fields: {', '.join(wt_missing)}"
            )

        bank = wt.get("bank", {})
        if (
            "intermediary" not in bank
            or "final" not in bank
            or "beneficiary" not in bank
        ):
            raise InvoiceValidationError(
                "wire_transfer.bank must have 'intermediary', 'final', and 'beneficiary'"
            )

        # Validate intermediary
        intermediary = bank.get("intermediary", {})
        if not all(k in intermediary for k in ["name", "swift", "routing"]):
            raise InvoiceValidationError(
                "wire_transfer.bank.intermediary must have 'name', 'swift', 'routing'"
            )

        # Validate final bank
        final = bank.get("final", {})
        if not all(k in final for k in ["name", "swift", "account_number"]):
            raise InvoiceValidationError(
                "wire_transfer.bank.final must have 'name', 'swift', 'account_number'"
            )

        # Validate beneficiary
        beneficiary = bank.get("beneficiary", {})
        if not all(k in beneficiary for k in ["name", "iban"]):
            raise InvoiceValidationError(
                "wire_transfer.bank.beneficiary must have 'name', 'iban'"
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
    """
    Generate a PDF invoice from the provided data.

    Args:
        data: Invoice data dictionary (will be validated)
        filename: Output PDF filename
        page_size: Page size (A4 or letter)

    Raises:
        InvoiceValidationError: If data is missing required fields
    """
    # Validate data before processing
    validate_invoice_data(data)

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
    client_extra = data["client"].get("extra", "")
    contractor_extra = data["contractor"].get("extra", "")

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
                            f"{data['client']['name']}<br/>{client_extra}",
                            styles["value"],
                        ),
                        P(
                            f"{data['contractor']['name']}<br/>{contractor_extra}",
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
    # Get currency from data, default to USD
    currency = data.get("currency", "USD")
    currency_symbol = {"USD": "$", "EUR": "€", "GBP": "£", "BRL": "R$"}.get(
        currency, currency + " "
    )

    story.extend(
        [
            Spacer(1, 12),
            Table(
                [
                    [
                        P("Description", styles["table_header"]),
                        P(f"Amount ({currency})", styles["table_header"]),
                    ]
                ]
                + [
                    [
                        P(s["description"], styles["table_cell"]),
                        P(f"{currency_symbol}{s['amount']:,.2f}", styles["table_cell"]),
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
                [
                    [
                        P("Total Due:", styles["total"]),
                        P(f"{currency_symbol}{total:,.2f}", styles["total"]),
                    ]
                ],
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
        story.extend(
            [
                Spacer(1, 12),
                P("Wire-Transfer / SWIFT Instructions", styles["heading"]),
            ]
        )

        bank_rows = [
            ("Owner Type:", wt["owner_type"]),
            ("Legal Business Name:", wt["legal_name"]),
            (
                "Address:",
                f"{wt['street']}, {wt['city']} – {wt['state']}, {wt['zip']}, {wt['country']}",
            ),
            (
                "FIELD 56A – Intermediary Bank:",
                f"{wt['bank']['intermediary']['name']}<br/>SWIFT {wt['bank']['intermediary']['swift']}<br/>ABA {wt['bank']['intermediary']['routing']}",
            ),
            (
                "FIELD 57A – Final Bank:",
                f"{wt['bank']['final']['name']}<br/>SWIFT {wt['bank']['final']['swift']}<br/>Acct# {wt['bank']['final']['account_number']}",
            ),
            (
                "FIELD 59 – Beneficiary / IBAN:",
                f"{wt['bank']['beneficiary']['name']}<br/>IBAN {wt['bank']['beneficiary']['iban']}",
            ),
            ("FIELD 70 – Reference (CNPJ):", wt["cnpj"]),
        ]

        story.append(
            Table(
                [
                    [P(lbl, styles["label"]), P(val, styles["value"])]
                    for lbl, val in bank_rows
                ],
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
        sys.argv[2]
        if len(sys.argv) > 2
        else f"invoice_{datetime.now():%Y%m%d_%H%M%S}.pdf"
    )

    if not os.path.isfile(json_path):
        sys.exit(f"JSON file not found: {json_path}")

    os.makedirs("invoices", exist_ok=True)
    output_pdf = os.path.join("invoices", os.path.basename(out_arg))

    with open(json_path, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            sys.exit(f"Invalid JSON in {json_path}: {e}")

    try:
        page_sz = letter if data.get("page_size", "A4").lower() == "letter" else A4
        generate_invoice(data, output_pdf, page_size=page_sz)
        print("Invoice generated ➜", output_pdf)
    except InvoiceValidationError as e:
        sys.exit(f"Validation error: {e}")
