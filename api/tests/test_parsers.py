from app.ingest import detect_format, ingest
from app.ingest.pdf import ingest_pdf


def test_xlsx_has_cell_refs(samples):
    d, atts = ingest((samples / "Packing_List.xlsx").read_bytes(), "xlsx")
    assert atts == []
    assert "## Sheet: Packing List" in d.text
    assert "B4=" in d.text and "SYNTHETIC SAMPLE" in d.text
    assert "46800" in d.text and "42350" in d.text  # planted PL values


def test_eml_body_and_attachment(samples):
    d, atts = ingest((samples / "Shipping_Instructions.eml").read_bytes(), "email")
    assert "Subject: Shipping instructions - SHP-0142" in d.text
    assert "Gross Weight: 43,000.00 KGS" in d.text
    assert "HS Code" not in d.text  # planted: SI has no HS code
    assert [n for n, _ in atts] == ["Packing_List.xlsx"]
    assert atts[0][1] == (samples / "Packing_List.xlsx").read_bytes()


def test_pdf_text_layer_no_vision(samples):
    d = ingest_pdf((samples / "Commercial_Invoice.pdf").read_bytes())
    assert d.images == [] and "FOB Value USD 24,000.00" in d.text


def test_scan_png_goes_to_vision(samples):
    d, _ = ingest((samples / "Commercial_Invoice_scan.png").read_bytes(), "image")
    assert d.text is None and len(d.images) == 1 and d.images[0][:4] == b"\x89PNG"


def test_detect_format():
    assert detect_format("a.PDF") == "pdf" and detect_format("a.jpeg") == "image"
    assert detect_format("a.docx") is None
