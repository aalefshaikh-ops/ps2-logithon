import hashlib
import json
from pathlib import Path

from ..config import settings
from .prompts import PROMPT_VERSION


def key(file_sha256: str, model: str, task: str) -> str:
    # task is part of the key so classify and extract results never overwrite each other
    return hashlib.sha256(f"{file_sha256}|{model}|{PROMPT_VERSION}|{task}".encode()).hexdigest()


def _path(k: str, cache_dir: Path | None) -> Path:
    return (cache_dir or settings.cache_dir) / f"{k}.json"


def get(k: str, cache_dir: Path | None = None):
    p = _path(k, cache_dir)
    return json.loads(p.read_text()) if p.exists() else None


def put(k: str, value, cache_dir: Path | None = None) -> None:
    p = _path(k, cache_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, indent=1))
