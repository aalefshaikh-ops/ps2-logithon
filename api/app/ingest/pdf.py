import io

import pdfplumber
import pypdfium2 as pdfium

from ..llm.base import DocInput

MIN_TEXT_CHARS = 30  # fewer than this on a page => treat as scanned, send to vision


def render_page_png(data: bytes, page_index: int, scale: float = 2.0) -> bytes:
    pdf = pdfium.PdfDocument(data)
    img = pdf[page_index].render(scale=scale).to_pil()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def ingest_pdf(data: bytes) -> DocInput:
    texts, images = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages):
            t = (page.extract_text() or "").strip()
            if len(t) < MIN_TEXT_CHARS:
                images.append(render_page_png(data, i))
                texts.append(f"[page {i + 1}: scanned, see image]")
            else:
                texts.append(f"[page {i + 1}]\n{t}")
    return DocInput(text="\n\n".join(texts), images=images)
