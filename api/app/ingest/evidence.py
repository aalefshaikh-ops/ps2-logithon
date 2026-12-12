"""Match normalized values against actual source content and locate their display coordinates."""
import io
import re
from difflib import SequenceMatcher

import pdfplumber
from openpyxl import load_workbook
from PIL import Image

from ..fields import DATE_FIELDS, NUMERIC_FIELDS
from .normalize import NUMBER_TOKEN, normalize_field, number_hint
from .pdf import MIN_TEXT_CHARS

WEIGHT_UNIT = re.compile(r"\s*(?:kilograms?|kgs?|gms?|g|mt|tonnes?|tons?|lbs?)\b", re.I)
TOKEN = re.compile(r"\S+")


def match(key, value, text, *, fuzzy=True, hint=None):
    """Return (evidence, start, end) for the best match within text."""
    if not value:
        return 0.0, 0, 0
    if key in NUMERIC_FIELDS:
        for number in NUMBER_TOKEN.finditer(text):
            end = number.end()
            if key.endswith("_weight_kg") and (unit := WEIGHT_UNIT.match(text, end)):
                end = unit.end()
            if normalize_field(key, text[number.start():end], hint) == value:
                return 1.0, number.start(), end
        return 0.0, 0, 0
    if key in DATE_FIELDS or key == "hs_code":
        pattern = (r"\b(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}|"
                   r"\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{2,4}|[A-Za-z]{3,9} \d{1,2}, \d{4})\b"
                   if key in DATE_FIELDS else r"(?<!\w)\d+(?:[.-]\d+)*(?!\w)")
        for candidate in re.finditer(pattern, text):
            if normalize_field(key, candidate.group()) == value:
                return 1.0, *candidate.span()
        return 0.0, 0, 0
    pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, value.split())) + r"(?!\w)"
    if exact := re.search(pattern, text, re.I):
        return 1.0, *exact.span()
    if not fuzzy or len(value) < 8 or key in {"seller_iec", "currency", "incoterm"}:
        return 0.0, 0, 0
    tokens = list(TOKEN.finditer(text))
    width = len(value.split())
    best = (0.0, 0, 0)
    for i, token in enumerate(tokens):
        for size in range(max(1, width - 1), width + 2):
            if i + size > len(tokens):
                continue
            start, end = token.start(), tokens[i + size - 1].end()
            candidate = " ".join(text[start:end].split()).strip(".,:;")
            ratio = SequenceMatcher(None, value.casefold(), candidate.casefold()).ratio()
            if ratio >= 0.9 and ratio > best[0]:
                best = ratio, start, end
    return (0.7, *best[1:]) if best[0] else best


def page_sizes(path: str, fmt: str) -> list[dict]:
    if fmt == "pdf":
        with pdfplumber.open(path) as pdf:
            return [{"page": p.page_number, "width": p.width, "height": p.height} for p in pdf.pages]
    if fmt == "image":
        with Image.open(path) as img:
            return [{"page": 1, "width": img.width, "height": img.height}]
    return []


class Evidence:
    def __init__(self, data: bytes, fmt: str, text: str | None):
        self.fmt = fmt
        self.text = text or ""
        self.pages = []
        self.cells = {}
        if fmt == "pdf":
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                for p in pdf.pages:
                    words = (p.extract_words() if len((p.extract_text() or "").strip()) >= MIN_TEXT_CHARS
                             else [])
                    self.pages.append((p.page_number, p.width, p.height, words))
        if fmt == "xlsx":
            with io.BytesIO(data) as stream:
                wb = load_workbook(stream, data_only=True, read_only=True)
                try:
                    self.cells = {f"{sheet.title}!{cell.coordinate}": cell.value
                                  for sheet in wb for row in sheet.iter_rows() for cell in row
                                  if cell.value is not None}
                finally:
                    wb.close()

    def numeric_hint(self, fields):
        if self.fmt == "image" or (self.pages and not any(words for _, _, _, words in self.pages)):
            # Scans expose numeric tokens only through the extraction and its quoted snippet.
            return number_hint(str(row["value"]) for key, row in fields.items() if key in NUMERIC_FIELDS
                               and isinstance(row["value"], str) and row["value"] in (row["source_snippet"] or ""))
        if self.fmt == "xlsx":
            tokens = (m.group() for cell in self.cells.values() if isinstance(cell, str)
                      for m in NUMBER_TOKEN.finditer(cell))
        else:
            tokens = (m.group() for m in NUMBER_TOKEN.finditer(self.text))
        return number_hint(tokens)

    def locate(self, key, value, page, snippet, number_format=None):
        if self.fmt == "image":
            return (0.5 if value else 0.0), "vision", 1, None, snippet
        if self.fmt == "pdf":
            return self._pdf(key, value, page, snippet, number_format)
        if self.fmt == "xlsx":
            # Accept a verified model citation or recover the cell from the value and cited coordinate.
            coords = set(re.findall(r"\b[A-Z]+[1-9]\d*\b", snippet or ""))
            cells = sorted(self.cells, key=lambda ref: (ref != snippet, ref.rsplit("!", 1)[1] not in coords))
            best = (0.0, None)
            for ref in cells:
                cell = self.cells[ref]
                score = float(bool(value) and normalize_field(key, cell, number_format) == value)
                if not score and key not in NUMERIC_FIELDS | DATE_FIELDS | {"hs_code"}:
                    score = match(key, value, str(cell))[0]
                if score > best[0]:
                    best = score, ref
                if score == 1.0:
                    break
            return best[0], "cell", None, None, best[1]
        text = self.text.partition("\n\n")[2] if self.fmt == "email" else self.text
        evidence, start, end = match(key, value, text, hint=number_format)
        kind = "email_text" if self.fmt == "email" else "cell"
        return evidence, kind, None, None, (snippet or text[start:end] or None)

    def _pdf(self, key, value, page, snippet, number_format):
        best = (0.0, "pdf_text", None, None, snippet)
        for num, width, height, words in sorted(self.pages, key=lambda p: p[0] != page):
            if not words:
                if num == page or all(not p[3] for p in self.pages):
                    return (0.5 if value else 0.0), "vision", num, None, snippet
                continue
            text = " ".join(w["text"] for w in words)
            # Search the cited phrase first. FOB value and invoice total may have identical amounts.
            hint = re.search(r"\s+".join(map(re.escape, snippet.split())), text, re.I) if snippet else None
            score, start, end = match(key, value, hint.group(), fuzzy=False, hint=number_format) if hint else (0, 0, 0)
            if score:
                start, end = start + hint.start(), end + hint.start()
            else:
                score, start, end = match(key, value, text, hint=number_format)
            if score <= best[0]:
                continue
            hits = [w for w, t in zip(words, TOKEN.finditer(text)) if t.start() < end and t.end() > start]
            bbox = {"page": num, "x0": min(w["x0"] for w in hits), "top": min(w["top"] for w in hits),
                    "x1": max(w["x1"] for w in hits), "bottom": max(w["bottom"] for w in hits),
                    "page_w": width, "page_h": height}
            best = score, "pdf_text", num, bbox, snippet or text[start:end]
            if score == 1.0:
                break
        return best
