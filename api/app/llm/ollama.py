import base64
import json
import re

import httpx

from ..config import settings
from . import prompts
from .base import DocInput

TIMEOUT = 180


class OllamaError(RuntimeError):
    pass


class OllamaOfflineError(OllamaError):
    pass


def parse_json(content: str) -> dict:
    """Models sometimes wrap JSON in ```json fences or add prose; take the outermost object."""
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        a, b = s.find("{"), s.rfind("}")
        if a == -1 or b <= a:
            raise
        return json.loads(s[a:b + 1])


class OllamaProvider:
    name = "ollama"

    def __init__(self, url: str | None = None, model: str | None = None):
        self.url = (url or settings.ollama_url).rstrip("/")
        self.model = model or settings.ollama_model
        # qwen3.5 on Ollama 0.40 answers "structured output is unavailable" to `format`;
        # we detect that once and fall back to prompt-level JSON (still schema-validated by caller).
        self._format_ok = True

    def _post(self, payload: dict) -> str:
        last: Exception | None = None
        for _ in range(2):  # 1 retry
            try:
                r = httpx.post(f"{self.url}/api/chat", json=payload, timeout=TIMEOUT)
                if r.status_code != 200:
                    raise OllamaError(r.text[:300])
                return r.json()["message"]["content"]
            except (httpx.HTTPError, OllamaError, KeyError) as e:
                if "structured output is unavailable" in str(e):
                    raise
                last = e
        error_type = OllamaOfflineError if isinstance(last, (httpx.ConnectError, httpx.TimeoutException)) else OllamaError
        raise error_type(f"ollama request failed: {last}") from last

    def _payload(self, messages, schema=None):
        p = {
            "model": self.model, "stream": False, "think": False, "keep_alive": "10m",
            # thinking + sampling defaults of qwen3.5 are wrong for extraction
            "options": {"temperature": 0, "presence_penalty": 0},
            "messages": messages,
        }
        if schema is not None and self._format_ok:
            p["format"] = schema
        return p

    def extract(self, task: str, doc: DocInput, schema: dict) -> dict:
        images = [base64.b64encode(i).decode() for i in doc.images]
        msgs = prompts.build_messages(task, doc.text, images)
        if doc.doc_type:
            msgs[0]["content"] += f"\nThe operator selected document type {doc.doc_type}."
        msgs[0]["content"] += "\n" + prompts.json_instruction(schema)
        try:
            content = self._post(self._payload(msgs, schema))
        except OllamaError as e:
            if "structured output is unavailable" not in str(e):
                raise
            self._format_ok = False
            content = self._post(self._payload(msgs))
        return parse_json(content)

    def chat(self, messages: list[dict]) -> str:
        return self._post(self._payload(messages))

    def health(self) -> dict:
        try:
            tags = httpx.get(f"{self.url}/api/tags", timeout=3).json()
            names = [m["name"] for m in tags.get("models", [])]
            return {"reachable": True, "model": self.model, "model_present": self.model in names}
        except Exception as e:  # noqa: BLE001 - health must never raise
            return {"reachable": False, "model": self.model, "model_present": False, "error": str(e)[:120]}
