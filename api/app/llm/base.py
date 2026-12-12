from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class DocInput:
    text: str | None = None
    images: list[bytes] = field(default_factory=list)  # PNG bytes, one per vision page


class Provider(Protocol):
    name: str
    model: str

    def extract(self, task: str, doc: DocInput, schema: dict) -> dict:
        """task: 'extract' | 'classify'. Returns the parsed JSON object (unvalidated)."""

    def chat(self, messages: list[dict]) -> str: ...
