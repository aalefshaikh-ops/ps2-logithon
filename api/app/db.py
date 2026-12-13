from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

settings.upload_dir.mkdir(parents=True, exist_ok=True)
settings.cache_dir.mkdir(parents=True, exist_ok=True)
(settings.upload_dir.parent).mkdir(parents=True, exist_ok=True)

engine = create_engine(settings.database_url, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _pragmas(conn, _):
    conn.execute("PRAGMA foreign_keys=ON")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


FTS_DDL = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5"
    "(document_id UNINDEXED, shipment_ref, buyer, doc_type, text)"
)
# audit_event is insert-only: enforced in the database, not just by convention.
AUDIT_TRIGGERS = [
    "CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_event "
    "BEGIN SELECT RAISE(ABORT, 'audit_event is insert-only'); END",
    "CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_event "
    "BEGIN SELECT RAISE(ABORT, 'audit_event is insert-only'); END",
]


def init_db():
    from . import models  # noqa: F401  (register tables)

    Base.metadata.create_all(engine)
    with engine.begin() as c:
        # create_all leaves existing S1 demo databases intact.
        for table, columns in {
            "document": {"progress": "TEXT", "error": "TEXT",
                         "classification_pending": "BOOLEAN NOT NULL DEFAULT 0",
                         "type_override": "BOOLEAN NOT NULL DEFAULT 0",
                         "held": "BOOLEAN NOT NULL DEFAULT 0", "hold_json": "TEXT"},
            "extracted_field": {"confidence_detail": "TEXT", "source_kind": "TEXT"},
            "issue": {"issue_key": "TEXT", "required_doc_type": "TEXT",
                      "majority_value": "TEXT", "note": "TEXT", "suggestion_method": "TEXT",
                      "resolution_json": "TEXT", "decision_hash": "TEXT"},
            "rule_version": {"cap_uqc": "TEXT"},
            "approval": {"source_document_id": "INTEGER REFERENCES document(id)",
                         "values_hash": "TEXT", "requested_by": "TEXT"},
        }.items():
            existing = {row[1] for row in c.exec_driver_sql(f"PRAGMA table_info({table})")}
            for column, ddl in columns.items():
                if column not in existing:
                    try:
                        c.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                    except OperationalError as exc:  # the API and webhook app may migrate at the same moment
                        if "duplicate column" not in str(exc):
                            raise
        c.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS issue_shipment_key "
                          "ON issue (shipment_id, issue_key)")
        c.execute(text(FTS_DDL))
        for ddl in AUDIT_TRIGGERS:
            c.execute(text(ddl))
