"""Single-process extraction queue with a worker session for each document."""
import asyncio
import logging

from starlette.concurrency import run_in_threadpool

from . import audit, documents
from . import models as m
from .db import SessionLocal
from .llm.ollama import OllamaOfflineError

log = logging.getLogger(__name__)
lock = asyncio.Lock()


def queue(task_list, db, docs):
    ids = []
    for doc in docs:
        if doc.status == "extracting":
            continue
        before = {"status": doc.status, "progress": doc.progress, "error": doc.error}
        doc.status, doc.progress, doc.error = "extracting", "Queued for extraction", None
        ids.append(doc.id)
        audit.log(db, "user", "document.queue", "document", doc.id, before,
                  {"status": doc.status, "progress": doc.progress, "error": None})
    db.commit()
    if ids:
        task_list.add_task(run, ids)
    return ids


async def run(ids):
    # The application lifespan owns the event loop. Each job runs blocking I/O off-loop.
    for did in ids:
        async with lock:
            await run_in_threadpool(_extract_one, did)


def fail(db, doc, error, *, user_error=None):
    before = {"status": doc.status, "progress": doc.progress, "error": doc.error}
    doc.status, doc.progress, doc.error = "failed", "Extraction failed", user_error or error[:500]
    audit.log(db, "system", "extract_failed", "document", doc.id, before,
              {"status": doc.status, "progress": doc.progress, "error": doc.error, "raw_error": error})


def _extract_one(did):
    with SessionLocal() as db:
        doc = db.get(m.Document, did)
        if not doc or doc.status != "extracting":
            return
        try:
            before = doc.progress
            doc.progress = ("Classifying and extracting fields" if doc.classification_pending
                            else "Extracting fields")
            audit.log(db, "system", "document.extract_start", "document", did,
                      {"progress": before}, {"progress": doc.progress})
            db.commit()
            documents.extract_document(db, doc)
        except Exception as err:
            db.rollback()
            log.exception("Extraction failed for document %s", did)
            message = ("AI model is offline. Start Ollama and click Retry."
                       if isinstance(err, OllamaOfflineError) else None)
            fail(db, doc, str(err) or type(err).__name__, user_error=message)
            db.commit()
