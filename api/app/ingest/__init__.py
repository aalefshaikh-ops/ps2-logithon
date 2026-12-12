from pathlib import Path

from ..llm.base import DocInput
from .eml import ParsedEmail, ingest_eml
from .image import ingest_image
from .pdf import ingest_pdf
from .tabular import ingest_csv, ingest_xlsx

_EXT = {".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image",
        ".xlsx": "xlsx", ".csv": "csv", ".eml": "email"}


def detect_format(filename: str) -> str | None:
    return _EXT.get(Path(filename).suffix.lower())


def ingest(data: bytes, source_format: str) -> tuple[DocInput, list[tuple[str, bytes]]]:
    """Returns (doc_input, attachments). Attachments only for email."""
    if source_format == "pdf":
        return ingest_pdf(data), []
    if source_format == "image":
        return ingest_image(data), []
    if source_format == "xlsx":
        return ingest_xlsx(data), []
    if source_format == "csv":
        return ingest_csv(data), []
    if source_format == "email":
        p: ParsedEmail = ingest_eml(data)
        return p.doc, p.attachments
    raise ValueError(f"unsupported format: {source_format}")
