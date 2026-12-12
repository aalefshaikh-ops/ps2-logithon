import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Isolate DB / uploads / cache BEFORE the app is imported (settings are read at import time).
_tmp = Path(tempfile.mkdtemp(prefix="exportalpha-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["CACHE_DIR"] = str(_tmp / "cache")

# Keep tests on the simulator unless a test explicitly supplies fake credentials.
for _key in ("WA_TOKEN", "WA_PHONE_ID", "WA_VERIFY_TOKEN", "WA_APP_SECRET", "DEMO_CLIENT_WHATSAPP",
             "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM", "TWILIO_WEBHOOK_BASE_URL"):
    os.environ[_key] = ""
os.environ["WA_PROVIDER"] = "meta"

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="session", autouse=True)
def samples():
    if not (SAMPLES / "SHP-0142" / "Packing_List.xlsx").exists():
        subprocess.run([sys.executable, str(SAMPLES / "generate.py")], check=True)
    return SAMPLES / "SHP-0142"


class MockProvider:
    name, model = "mock", "mock-model"

    def __init__(self, extract_out=None):
        self.calls = []
        self.extract_out = extract_out

    def extract(self, task, doc, schema):
        self.calls.append(task)
        if task == "classify":
            return {"doc_type": "CI", "confidence": 0.9}
        if callable(self.extract_out):
            return self.extract_out()
        return self.extract_out or {"fob_value": {"value": "USD 24,000.00", "confidence": 0.95,
                                                 "page": 1, "source_snippet": "FOB Value USD 24,000.00"}}

    def chat(self, messages):
        return "ok"


@pytest.fixture
def mock():
    return MockProvider()


@pytest.fixture(scope="session")
def db_session():
    from app.db import SessionLocal
    from app.seed import seed
    seed()
    with SessionLocal() as s:
        yield s
