import json
from typing import Any

from sqlalchemy.orm import Session

from .models import AuditEvent


def log(db: Session, actor: str, action: str, entity: str, entity_id: int | None,
        before: Any = None, after: Any = None) -> None:
    db.add(AuditEvent(
        actor=actor, action=action, entity=entity, entity_id=entity_id,
        before_json=json.dumps(before, default=str) if before is not None else None,
        after_json=json.dumps(after, default=str) if after is not None else None,
    ))
