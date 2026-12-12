from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parent.parent
ROOT = API_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env", API_DIR / ".env"), extra="ignore")

    auto_extract: bool = True
    demo_mode: bool = True  # enables POST /admin/reset-demo (loopback only); set DEMO_MODE=false elsewhere
    llm_provider: str = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:9b"
    gemini_api_key: str = ""
    wa_token: str = ""
    wa_phone_id: str = ""
    wa_verify_token: str = ""
    wa_app_secret: str = ""
    wa_provider: Literal["meta", "twilio"] = "meta"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""
    twilio_webhook_base_url: str = ""
    twilio_inbound_mode: Literal["poll", "webhook"] = "poll"
    demo_client_whatsapp: str = ""
    usd_inr: float = 92.0
    usd_inr_source: str = "ICEGATE ERAM rate set 34/2026, USD export, effective 04-12-2026 (trade-published tables)"
    database_url: str = f"sqlite:///{API_DIR / 'data' / 'app.db'}"
    upload_dir: Path = API_DIR / "data" / "uploads"
    cache_dir: Path = API_DIR / "cache"
    cors_origins: list[str] = ["http://localhost:3000"]


settings = Settings()
