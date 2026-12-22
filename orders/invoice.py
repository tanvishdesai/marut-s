"""GST invoice as a PDF."""

from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

INK = colors.HexColor("#16302b")
RULE = colors.HexColor("#c9d3cf")
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12.5, textColor=INK)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=2)
HEAD = ParagraphStyle("head", parent=BODY, fontName="Helvetica-Bold")
HEAD_RIGHT = ParagraphStyle("head_right", parent=HEAD, alignment=2)
TITLE = ParagraphStyle("title", parent=HEAD, fontSize=17, leading=21)


def money(value):
    """Indian digit grouping: 1,23,456.00"""
    whole, paise = f"{value:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*groups, tail]) + f".{paise}"


def gst_summary(order):
    """Totals per GST rate: {rate: [taxable, tax]}"""
    rows = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    for item in order.items.all():
        rows[item.gst_rate][0] += item.taxable
        rows[item.gst_rate][1] += item.tax
    return dict(sorted(rows.items()))


def split_tax(tax):
    """Two halves that always add back up to the tax."""
    half = (tax / 2).quantize(Decimal("0.01"))
    return half, tax - half


def build_invoice(order):
    def text(value, style=BODY):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {order.invoice_number}",
        author=settings.STORE_NAME,
    )
    width = document.width
    gstin = settings.STORE_GSTIN
    seller = f"{settings.STORE_ADDRESS}\nGSTIN: {gstin or 'not set'}"
    paid_on = timezone.localtime(order.paid_at).strftime("%d %b %Y")
    story = [
        Table(
            [
                [
                    [text(settings.STORE_NAME, TITLE), text(seller)],
                    [
                        text("Tax invoice" if gstin else "Sample invoice, not for tax use", HEAD_RIGHT),
                        text(f"No. {order.invoice_number}\nDate: {paid_on}\nOrder: {order.number}", RIGHT),
                    ],
                ]
            ],
            colWidths=[width * 0.55, width * 0.45],
            style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, 0), 0)],
        ),
        Spacer(1, 7 * mm),
        text("Bill to and ship to", HEAD),
        text(f"{order.ship_name}\n{order.ship_address}\nPhone: {order.ship_phone}"),
        text(f"Place of supply: {order.ship_state}"),
        Spacer(1, 6 * mm),
    ]

    rows = [
        [text("Item", HEAD), text("HSN", HEAD)]
        + [text(h, HEAD_RIGHT) for h in ("Qty", "Price", "GST", "Taxable", "Total")]
    ]
    for item in order.items.all():
        rows.append(
            [text(item.name), text(item.hsn_code or "-")]
            + [
                text(v, RIGHT)
                for v in (
                    item.quantity,
                    money(item.unit_price),
                    f"{item.gst_rate}%",
                    money(item.taxable),
                    money(item.line_total),
                )
            ]
        )
    lines = [
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    shares = [0.35, 0.09, 0.07, 0.13, 0.08, 0.14, 0.14]
    story.append(Table(rows, colWidths=[width * s for s in shares], repeatRows=1, style=TableStyle(lines)))

    totals = [["Taxable value", money(order.taxable)]]
    for rate, (_, tax) in gst_summary(order).items():
        if not tax:
            continue
        if order.same_state:
            cgst, sgst = split_tax(tax)
            totals += [[f"CGST {rate / 2:g}%", money(cgst)], [f"SGST {rate / 2:g}%", money(sgst)]]
        else:
            totals.append([f"IGST {rate}%", money(tax)])
    body = [[text(a), text(b, RIGHT)] for a, b in totals]
    body.append([text("Total (Rs.)", HEAD), text(money(order.total), HEAD_RIGHT)])
    story += [
        Spacer(1, 4 * mm),
        Table(
            body,
            colWidths=[width * 0.24, width * 0.18],
            hAlign="RIGHT",
            style=[("LINEABOVE", (0, -1), (-1, -1), 0.9, INK)],
        ),
        Spacer(1, 8 * mm),
        text("Prices include GST. This is a computer-generated invoice."),
    ]
    document.build(story)
    return buffer.getvalue()
