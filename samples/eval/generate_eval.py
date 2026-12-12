"""Generate the independent synthetic CI, PL and scan evaluation set."""
import json
import random
from decimal import Decimal
from pathlib import Path

import pypdfium2 as pdfium
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from PIL import ImageDraw, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent
CASES = (
    ("paper notebooks", "Maple Quay Stationery", "Tern Paperworks", "Canada", "Halifax", "USD", "48201010", "4.25"),
    ("ceramic planters", "Maison Rivage Jardin", "Clay Brook Studio", "France", "Le Havre", "EUR", "69149000", "3.50"),
    ("cotton napkins", "Dune Table Retail", "Spindle Vale Textiles", "United Arab Emirates", "Jebel Ali", "AED", "63025100", "8.75"),
    ("glass tumblers", "Nordhavn Home Stores", "Riverbank Glass", "Denmark", "Aarhus", "EUR", "70133700", "5.20"),
)
LABELS = {"po_no": "Buyer order", "invoice_no": "Invoice reference", "invoice_date": "Issued on",
          "buyer_name": "Bill To", "consignee": "Ship To", "seller_name": "Supplier",
          "seller_iec": "Exporter IEC", "product_description": "Description",
          "hs_code": "Tariff code (HS)", "quantity": "Qty", "unit": "UOM", "unit_price": "Price each",
          "total_value": "Invoice total", "currency": "Settlement currency", "incoterm": "Trade term",
          "fob_value": "FOB amount", "net_weight_kg": "Net mass kg", "gross_weight_kg": "Gross mass kg",
          "package_count": "Carton count", "port_of_loading": "Port of loading",
          "port_of_discharge": "Port of discharge", "destination_country": "Final destination"}
GROUP = ("product_description", "hs_code", "quantity", "unit", "unit_price")


def shown(key, value, index):
    if key == "invoice_date":
        year, month, day = value.split("-")
        return (value, f"{day}.{month}.{year}", f"{day}/{month}/{year}", f"{day}-{month}-{year}")[index]
    if key in ("unit_price", "total_value", "fob_value", "quantity", "net_weight_kg", "gross_weight_kg"):
        amount = Decimal(value)
        if key in ("quantity", "net_weight_kg", "gross_weight_kg"):
            return f"{amount:,.0f}" if index in (0, 2) else f"{amount:,.0f}".replace(",", ".")
        value = f"{amount:,.2f}"
        return value.translate(str.maketrans(",.", ".,")) if index in (1, 3) else value
    return value


def label(key, index):
    if key == "consignee" and index % 2:
        return "Consignee"
    if key == "quantity" and index % 2:
        return "Quantity"
    return LABELS[key]


def invoice(path, fields, index):
    pdf = Canvas(str(path), pagesize=A4, invariant=1)
    pdf.setTitle("Synthetic holdout invoice")
    pdf.setFillColorRGB(.08, .22, .25)
    pdf.rect(40, 731, 515, 65, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 23)
    pdf.drawString(55, 756, "Commercial Invoice" if index % 2 == 0 else "EXPORT INVOICE")
    pdf.setFont("Helvetica", 10)
    pdf.drawRightString(535, 777, "SYNTHETIC SAMPLE")
    pdf.setFillColorRGB(.10, .15, .19)
    body = [(k, v) for k, v in fields.items() if k not in GROUP]
    if index in (0, 3):
        for i, (key, value) in enumerate(body):
            x, y = 55 + i % 2 * 250, 698 - i // 2 * 43
            pdf.setFont("Helvetica-Bold", 9)
            pdf.drawString(x, y, label(key, index).upper())
            pdf.setFont("Helvetica", 12)
            pdf.drawString(x, y - 15, shown(key, value, index))
    else:
        for i, (key, value) in enumerate(reversed(body)):
            x, y = 60, 699 - i * 23
            pdf.setFont("Helvetica", 11)
            pdf.drawString(x, y, f"{label(key, index)}:  {shown(key, value, index)}")
    pdf.setFillColorRGB(.88, .93, .92)
    pdf.rect(48, 246, 498, 31, fill=1, stroke=0)
    pdf.setFillColorRGB(.10, .15, .19)
    group = GROUP if index < 2 else tuple(reversed(GROUP))
    starts = (55, 229, 337, 417, 483) if index < 2 else (55, 133, 218, 309, 409)
    for key, x in zip(group, starts):
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(x, 258, label(key, index))
        pdf.setFont("Helvetica", 11)
        pdf.drawString(x, 225, shown(key, fields[key], index))
    pdf.setFont("Helvetica-Oblique", 9)
    pdf.drawString(55, 48, "SYNTHETIC SAMPLE · evaluation material")
    pdf.save()


def packing(path, fields, index):
    book = Workbook()
    sheet = book.active
    sheet.title = ("Carton Register", "Dispatch", "Load Sheet", "Packing Data")[index]
    sheet.append(["SYNTHETIC SAMPLE — Packing List"])
    sheet["A1"].font = Font(bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="18534B")
    pairs = [(label(k, index), shown(k, v, index)) for k, v in fields.items()]
    if index % 2 == 0:
        sheet.append([k for k, _ in pairs])
        sheet.append([v for _, v in pairs])
    else:
        for key, value in reversed(pairs):
            sheet.append([None, key, None, value])
    for column in ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J"):
        sheet.column_dimensions[column].width = 27
    book.save(path)
    book.close()


def scan(pdf_path, png_path, index):
    pdf = pdfium.PdfDocument(str(pdf_path))
    page = pdf[0]
    try:
        image = page.render(scale=1.65).to_pil().convert("L")
    finally:
        page.close()
        pdf.close()
    image = image.rotate((2.0, -2.5, 2.7, -1.8)[index], fillcolor=251,
                         resample=3, expand=True).filter(ImageFilter.GaussianBlur(.55))
    rng = random.Random(300 + index)
    draw = ImageDraw.Draw(image)
    for _ in range(2100):
        draw.point((rng.randrange(image.width), rng.randrange(image.height)), fill=rng.randrange(140, 247))
    image.save(png_path, optimize=True)


def generate():
    shipments = {}
    for index, (product, buyer, seller, country, port, currency, hs, price) in enumerate(CASES):
        n = index + 1
        ref = f"EVAL-{n:02d}"
        qty, net, gross = 1240 + 100 * index, 710 + 90 * index, 860 + 105 * index
        total = Decimal(price) * qty
        ci = {"po_no": f"EH-{913+n}", "invoice_no": f"XT/{661+n}/26", "invoice_date": f"2026-10-{11+n}",
              "buyer_name": buyer, "consignee": buyer, "seller_name": seller,
              "seller_iec": f"059400780{n}", "product_description": product, "hs_code": hs,
              "quantity": str(qty), "unit": "PCS", "unit_price": price, "total_value": str(total),
              "currency": currency, "incoterm": "FOB", "fob_value": str(total),
              "net_weight_kg": str(net), "gross_weight_kg": str(gross),
              "port_of_loading": "Chennai (INMAA)", "port_of_discharge": port,
              "destination_country": country}
        pl = {key: ci[key] for key in ("invoice_no", "invoice_date", "buyer_name", "consignee",
              "product_description", "quantity", "unit", "net_weight_kg", "gross_weight_kg")}
        pl.update(quantity=str(qty + 37), gross_weight_kg=str(gross + 55), package_count=str(40 + index * 5))
        names = {format: f"{ref}-{suffix}" for format, suffix in
                 (("pdf", "invoice.pdf"), ("scan", "invoice-scan.png"), ("xlsx", "packing.xlsx"))}
        invoice(ROOT / names["pdf"], ci, index)
        packing(ROOT / names["xlsx"], pl, index)
        scan(ROOT / names["pdf"], ROOT / names["scan"], index)
        shipments[ref] = {"documents": {
            name: {"format": kind, "doc_type": "PL" if kind == "xlsx" else "CI",
                   "fields": pl if kind == "xlsx" else ci} for kind, name in names.items()},
            "planted_errors": [{"kind": "mismatch", "field_key": key,
                                "values": {"CI": ci[key], "PL": pl[key]}}
                               for key in ("quantity", "gross_weight_kg")]}
    (ROOT / "eval_truth.json").write_text(json.dumps({"synthetic": True, "shipments": shipments}, indent=2) + "\n")


if __name__ == "__main__":
    generate()
