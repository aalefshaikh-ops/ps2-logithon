from .base import DocInput


class GeminiProvider:
    """Fallback stub: selectable via LLM_PROVIDER=gemini, no key needed to boot."""
    name = "gemini"
    model = "gemini-stub"

    def extract(self, task: str, doc: DocInput, schema: dict) -> dict:
        raise NotImplementedError("GeminiProvider is a stub; set LLM_PROVIDER=ollama")

    def chat(self, messages: list[dict]) -> str:
        raise NotImplementedError("GeminiProvider is a stub; set LLM_PROVIDER=ollama")

    def health(self) -> dict:
        return {"reachable": False, "model": self.model, "model_present": False, "error": "stub"}
