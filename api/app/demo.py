"""In-process demo reset. Deleting app.db under a running server leaves it holding the deleted file
("attempt to write a readonly database"), so the server resets itself instead."""
import shutil

from sqlalchemy import select, text

from . import models as m
from .config import settings
from .db import Base, SessionLocal, engine, init_db
from .seed import seed


class ResetBlocked(RuntimeError):
    pass


def reset() -> dict:
    with SessionLocal() as db:
        busy = db.scalars(select(m.Document.id).where(m.Document.status == "extracting")).all()
    if busy:  # a background extraction would write to rows that no longer exist
        raise ResetBlocked(f"{len(busy)} document(s) are still being extracted; retry in a moment")
    engine.dispose()
    Base.metadata.drop_all(engine)
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS doc_fts"))  # FTS5 virtual table is not in the metadata
    shutil.rmtree(settings.upload_dir, ignore_errors=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    seed()  # api/cache is left alone on purpose: it keeps the demo's extractions warm
    with SessionLocal() as db:
        return {"status": "reset", "shipments": list(db.scalars(select(m.Shipment.ref).order_by(m.Shipment.id)))}
