"""Cache + validate + retry wrapper around a Provider. The only entry point ingestion uses."""
import logging
from pathlib import Path

from pydantic import ValidationError

from ..config import settings
from . import cache
from .base import DocInput, Provider
from .gemini import GeminiProvider
from .ollama import OllamaProvider
from .schemas import (LOW_CONFIDENCE, ClassifyResult, FieldValue, classify_schema,
                      extraction_schema, validate_extraction)

log = logging.getLogger(__name__)
_provider: Provider | None = None


def get_provider() -> Provider:
    global _provider
    if _provider is None:
        _provider = GeminiProvider() if settings.llm_provider == "gemini" else OllamaProvider()
    return _provider


def _run(provider: Provider, task: str, doc: DocInput, schema: dict, validate):
    last = None
    for _ in range(2):  # first try + one retry on invalid output
        try:
            return validate(provider.extract(task, doc, schema)), False
        except (ValidationError, ValueError) as e:  # JSONDecodeError is a ValueError
            last = e
            log.warning("invalid %s output, retrying: %s", task, str(e)[:200])
    log.error("%s output invalid after retry: %s", task, str(last)[:200])
    return None, True


def extract_fields(doc: DocInput, file_sha256: str, provider: Provider | None = None,
                   cache_dir: Path | None = None, *, doc_type: str | None = None,
                   strict: bool = False) -> tuple[dict[str, dict], bool]:
    """Returns ({field_key: {value, confidence, page, source_snippet}}, cache_hit)."""
    provider = provider or get_provider()
    k = cache.key(file_sha256, provider.model, f"extract:{doc_type}" if doc_type else "extract")
    if doc_type:
        doc = DocInput(text=doc.text, images=doc.images, doc_type=doc_type)
    if (hit := cache.get(k, cache_dir)) is not None:
        return hit, True
    fields, failed = _run(provider, "extract", doc, extraction_schema(), validate_extraction)
    if failed and strict:
        raise ValueError("Invalid extraction output after retry")
    if failed:  # do not cache failures
        return {key: FieldValue(confidence=LOW_CONFIDENCE).model_dump()
                for key in extraction_schema()["properties"]}, False
    out = {key: fv.model_dump() for key, fv in fields.items()}
    cache.put(k, out, cache_dir)
    return out, False


def classify(doc: DocInput, file_sha256: str, provider: Provider | None = None,
             cache_dir: Path | None = None) -> tuple[ClassifyResult, bool]:
    provider = provider or get_provider()
    k = cache.key(file_sha256, provider.model, "classify")
    if (hit := cache.get(k, cache_dir)) is not None:
        return ClassifyResult(**hit), True
    res, failed = _run(provider, "classify", doc, classify_schema(), ClassifyResult.model_validate)
    if failed:
        return ClassifyResult(doc_type="OTHER", confidence=0.0), False
    cache.put(k, res.model_dump(), cache_dir)
    return res, False
