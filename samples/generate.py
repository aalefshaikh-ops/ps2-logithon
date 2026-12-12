"""Generates SYNTHETIC SAMPLE export documents + EXPECTED.json from one values dict per shipment,
so the only differences between documents are the planted errors listed in EXPECTED.json.
Run: api/.venv/bin/python samples/generate.py
"""
import json
import sys
from datetime import date
from email.message import EmailMessage
from pathlib import Path

import pypdfium2 as pdfium
from openpyxl import Workbook
from PIL import Image, ImageChops, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "api"))
from app.fields import REQUIRED_FIELDS  # noqa: E402  single source of field keys per doc type

STAMP = "SYNTHETIC SAMPLE - NOT A REAL DOCUMENT"
TITLES = {"PO": "PURCHASE ORDER", "CI": "COMMERCIAL INVOICE", "PL": "PACKING LIST",
          "SI": "SHIPPING INSTRUCTIONS", "SB": "SHIPPING BILL (DRAFT)"}
LABELS = {
    "po_no": "PO No", "invoice_no": "Invoice No", "invoice_date": "Invoice Date",
    "buyer_name": "Buyer", "buyer_address": "Buyer Address", "seller_name": "Exporter",
    "seller_iec": "IEC", "consignee": "Consignee", "product_description": "Description of Goods",
    "hs_code": "HS Code", "quantity": "Total Quantity", "unit": "Unit",
    "unit_price": "Unit Price", "total_value": "Total Invoice Value", "currency": "Currency",
    "incoterm": "Incoterm", "fob_value": "FOB Value", "net_weight_kg": "Net Weight",
    "gross_weight_kg": "Gross Weight", "package_count": "Total Packages",
    "port_of_loading": "Port of Loading", "port_of_discharge": "Port of Discharge",
    "destination_country": "Country of Destination",
}
DATE_FMT = {"PO": "%d/%m/%Y", "CI": "%d/%m/%Y", "PL": "%d-%b-%Y", "SB": "%d %b %Y", "SI": "%d/%m/%Y"}

BASE_0142 = dict(
    po_no="PO-AN-7731", invoice_no="KAE/EXP/0142/26-27", invoice_date="2026-12-05",
    buyer_name="Al Noor Foodstuff Trading LLC",
    buyer_address="Warehouse 7, Jebel Ali Free Zone, Dubai, United Arab Emirates",
    seller_name="Konkan Agro Exports", seller_iec="0311000142",
    consignee="Al Noor Foodstuff Trading LLC",
    product_description="Alphonso Mango Pulp, 850 g tins, 24 tins per carton",
    hs_code="20079910", quantity=48000, unit="TIN", unit_price=0.50, total_value=24000,
    currency="USD", incoterm="FOB", fob_value=24000, net_weight_kg=40800, gross_weight_kg=43000,
    package_count=2000, port_of_loading="Nhava Sheva (INNSA)", port_of_discharge="Jebel Ali (AEJEA)",
    destination_country="United Arab Emirates",
)
BASE_0151 = dict(
    BASE_0142, po_no="PO-MH-5520", invoice_no="SPH/EXP/0151/26-27", invoice_date="2026-12-08",
    buyer_name="Medico Health Distribution Ltd",
    buyer_address="Industrial Area, Nairobi, Kenya", seller_name="Sahyadri Pharma",
    seller_iec="0311000151", consignee="Medico Health Distribution Ltd",
    product_description="Paracetamol Tablets IP 500 mg, strips of 10, 100 strips per carton",
    hs_code="30049099", quantity=500, unit="CTN", unit_price=37.00, total_value=18500,
    fob_value=18500, net_weight_kg=3750, gross_weight_kg=4250, package_count=500,
    port_of_discharge="Mombasa (KEMBA)", destination_country="Kenya",
)


def money(v, cur):
    return f"{cur} {v:,.2f}"


def display(key, v, doc, vals):
    if key in ("total_value", "fob_value", "unit_price"):
        return money(v, vals["currency"])
    if key in ("net_weight_kg", "gross_weight_kg"):
        return f"{v:,.2f} KGS"
    if key in ("quantity", "package_count"):
        return f"{v:,}"
    if key == "invoice_date":
        return date.fromisoformat(v).strftime(DATE_FMT[doc])
    return str(v)


def doc_values(doc_type, base, override=None, drop=()):
    v = {k: base[k] for k in REQUIRED_FIELDS[doc_type] if k not in drop}
    v.update(override or {})
    return v


def make_pdf(path: Path, doc_type: str, vals: dict, ctx: dict):
    ss = getSampleStyleSheet()
    cell = ss["BodyText"]
    cell.fontSize = 9
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=22 * mm, bottomMargin=18 * mm)

    def frame(c, d):
        c.saveState()
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(colors.HexColor("#b00020"))
        c.drawString(18 * mm, A4[1] - 12 * mm, STAMP)
        c.drawString(18 * mm, 10 * mm, STAMP)
        c.restoreState()

    rows = [[Paragraph(f"<b>{LABELS[k]}</b>", cell),
             Paragraph(display(k, v, doc_type, ctx).replace("&", "&amp;"), cell)]
            for k, v in vals.items()]
    t = Table(rows, colWidths=[55 * mm, 115 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story = [Paragraph(TITLES[doc_type], ss["Title"]), Paragraph(ctx["ref_line"], ss["Italic"]),
             Spacer(1, 6 * mm), t]
    doc.build(story, onFirstPage=frame, onLaterPages=frame)


def make_xlsx(path: Path, vals: dict, ctx: dict):
    wb = Workbook()
    ws = wb.active
    ws.title = "Packing List"
    ws["A1"] = "PACKING LIST"
    ws["A2"] = STAMP
    r = 4
    for k, v in vals.items():
        ws.cell(r, 1, LABELS[k])
        ws.cell(r, 2, display(k, v, "PL", ctx) if k in ("invoice_date",) else v)
        r += 1
    r += 1
    ws.cell(r, 1, "Lot"), ws.cell(r, 2, "Cartons"), ws.cell(r, 3, "Tins per carton")
    ws.cell(r + 1, 1, "Lot A"), ws.cell(r + 1, 2, vals["package_count"] // 2), ws.cell(r + 1, 3, 24)
    ws.cell(r + 2, 1, "Lot B"), ws.cell(r + 2, 2, vals["package_count"] // 2), ws.cell(r + 2, 3, 24)
    wb.save(path)


def make_eml(path: Path, vals: dict, ctx: dict, pl_path: Path):
    m = EmailMessage()
    m["From"] = "dispatch@konkan-agro.example"
    m["To"] = "docs@demo-forwarders.example"
    m["Subject"] = f"Shipping instructions - {ctx['ref']} - {STAMP}"
    body = [STAMP, "", "Dear team, please book as per the details below:", ""]
    body += [f"{LABELS[k]}: {display(k, v, 'SI', ctx)}" for k, v in vals.items()]
    body += ["", "Packing list attached.", "", "Regards,", "Konkan Agro Exports (synthetic)"]
    m.set_content("\n".join(body))
    m.add_attachment(pl_path.read_bytes(), maintype="application",
                     subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     filename="Packing_List.xlsx")
    path.write_bytes(bytes(m))


def make_scan(pdf_path: Path, png_path: Path):
    page = pdfium.PdfDocument(str(pdf_path))[0].render(scale=2).to_pil().convert("L")
    page = page.rotate(1.6, expand=True, fillcolor=255, resample=Image.BICUBIC)
    noise = Image.effect_noise(page.size, 18)
    page = ImageChops.multiply(page, ImageChops.invert(noise).point(lambda p: 230 + p // 10))
    page.filter(ImageFilter.GaussianBlur(0.6)).convert("RGB").save(png_path)


def build_shipment(ref, base, out: Path, ctx_extra: dict):
    out.mkdir(parents=True, exist_ok=True)
    ctx = {"currency": base["currency"], "ref": ref, "ref_line": f"Shipment {ref}"}
    spec = {  # file -> (doc_type, values)
        "PO": doc_values("PO", base),
        "CI": doc_values("CI", base),
        "PL": doc_values("PL", base, ctx_extra.get("PL")),
        "SI": doc_values("SI", base, drop=ctx_extra.get("SI_DROP", ())),
        "SB": doc_values("SB", base, ctx_extra.get("SB")),
    }
    files = {}
    for dt, name in (("PO", "PO.pdf"), ("CI", "Commercial_Invoice.pdf"), ("SB", "Draft_Shipping_Bill.pdf")):
        make_pdf(out / name, dt, spec[dt], ctx)
        files[name] = (dt, spec[dt])
    make_xlsx(out / "Packing_List.xlsx", spec["PL"], ctx)
    files["Packing_List.xlsx"] = ("PL", spec["PL"])
    make_eml(out / "Shipping_Instructions.eml", spec["SI"], ctx, out / "Packing_List.xlsx")
    files["Shipping_Instructions.eml"] = ("SI", spec["SI"])
    return ctx, files


def main():
    # SHP-0142: planted errors live in the PL and SB (totals cells keyed wrong) and SI (no HS)
    pl_bad = {"quantity": 46800, "gross_weight_kg": 42350}
    sb_bad = {"fob_value": 21600}
    out = ROOT / "SHP-0142"
    ctx, files = build_shipment("SHP-0142", BASE_0142, out,
                                {"PL": pl_bad, "SB": sb_bad, "SI_DROP": ("hs_code",)})
    make_scan(out / "Commercial_Invoice.pdf", out / "Commercial_Invoice_scan.png")
    files["Commercial_Invoice_scan.png"] = files["Commercial_Invoice.pdf"]

    # Corrected/: replacement SB + PL
    cor = out / "Corrected"
    cor.mkdir(exist_ok=True)
    sb_ok = doc_values("SB", BASE_0142)
    make_pdf(cor / "Draft_Shipping_Bill.pdf", "SB", sb_ok, ctx)
    pl_ok = doc_values("PL", BASE_0142)
    make_xlsx(cor / "Packing_List.xlsx", pl_ok, ctx)

    # SHP-0151 (pharma): every standard doc consistent, drug export licence deliberately absent
    out2 = ROOT / "SHP-0151"
    ctx2, files2 = build_shipment("SHP-0151", BASE_0151, out2, {})

    def exp(files_):
        return {n: {"doc_type": dt, "fields": {k: v for k, v in vals.items()}}
                for n, (dt, vals) in files_.items()}

    expected = {
        "_note": "SYNTHETIC. Ground truth = what each sample document states, normalized "
                 "(numbers plain, dates ISO, weights kg, HS digits). HS codes/rates/IEC are "
                 "illustrative and must not be used for real filings.",
        "shipments": {
            "SHP-0142": {
                "documents": exp(files),
                "planted_errors": [
                    {"id": "E1", "kind": "mismatch", "field_key": "fob_value", "values": {
                        "CI": 24000, "SB": 21600}, "note": "SB total_value stays 24000; only FOB differs"},
                    {"id": "E2", "kind": "mismatch", "field_key": "quantity", "values": {
                        "PO": 48000, "CI": 48000, "SB": 48000, "PL": 46800},
                     "note": "PL total-quantity cell mis-keyed; its lot rows still sum to 48,000"},
                    {"id": "E3", "kind": "mismatch", "field_key": "gross_weight_kg", "values": {
                        "PL": 42350, "SI": 43000, "SB": 43000}, "note": "PL gross total mis-keyed"},
                    {"id": "E4", "kind": "missing_field", "field_key": "hs_code", "documents": ["SI"]},
                ],
                "expected_missing_documents": [],
                "known_dedupe": "Packing_List.xlsx and the eml attachment are byte-identical (same sha256)",
                "incentive_scenario": {"fob_correct_usd": 24000, "fob_wrong_usd": 21600,
                                       "usd_inr": 92, "rate_pct": 2.4,
                                       "rodtep_correct_inr": 52992.00, "rodtep_wrong_inr": 47692.80},
            },
            "SHP-0151": {
                "documents": exp(files2), "planted_errors": [],
                "expected_missing_documents": ["DRUG_EXPORT_LICENCE"],
            },
        },
    }
    (ROOT / "EXPECTED.json").write_text(json.dumps(expected, indent=2))
    print("generated:", *sorted(str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file()
                                and p.suffix in (".pdf", ".xlsx", ".eml", ".png", ".json")), sep="\n  ")


if __name__ == "__main__":
    main()
