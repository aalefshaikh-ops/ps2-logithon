from pydantic import BaseModel, Field, field_validator

from ..fields import DOC_TYPES, FIELD_KEYS

LOW_CONFIDENCE = 0.2  # used when output stays invalid after the retry


class FieldValue(BaseModel):
    value: str | int | float | None = None
    confidence: float = Field(ge=0, le=1, default=0.0)
    page: int | None = None
    source_snippet: str | None = None

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp(cls, v):
        try:
            return min(1.0, max(0.0, float(v)))
        except (TypeError, ValueError):
            return 0.0


class ClassifyResult(BaseModel):
    doc_type: str
    confidence: float = Field(ge=0, le=1)

    @field_validator("doc_type")
    @classmethod
    def _known(cls, v):
        v = v.strip().upper()
        return v if v in DOC_TYPES else "OTHER"


def extraction_schema() -> dict:
    """JSON schema sent as Ollama `format` (when supported) and shown in the prompt."""
    fv = {
        "type": "object",
        "properties": {
            "value": {"type": ["string", "number", "null"]},
            "confidence": {"type": "number"},
            "page": {"type": ["integer", "null"]},
            "source_snippet": {"type": ["string", "null"]},
        },
        "required": ["value", "confidence", "page", "source_snippet"],
    }
    return {"type": "object", "properties": {k: fv for k in FIELD_KEYS}, "required": FIELD_KEYS}


def classify_schema() -> dict:
    return {"type": "object", "properties": {
        "doc_type": {"type": "string", "enum": DOC_TYPES},
        "confidence": {"type": "number"}}, "required": ["doc_type", "confidence"]}


def validate_extraction(raw: dict) -> dict[str, FieldValue]:
    """Unknown keys are dropped; missing keys become null. Raises ValidationError on bad shapes."""
    if not isinstance(raw, dict):
        raise ValueError("extraction output is not a JSON object")
    out = {}
    for k in FIELD_KEYS:
        v = raw.get(k)
        if isinstance(v, dict):
            out[k] = FieldValue.model_validate(v)
        elif v is None:
            out[k] = FieldValue()
        else:  # model returned a bare value instead of the object
            out[k] = FieldValue(value=v, confidence=LOW_CONFIDENCE)
    return out
