"""Tables exactly as listed in docs/04_DATA_SCHEMA.md. doc_fts (FTS5) is raw DDL in db.py."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _now() -> datetime:
    return datetime.utcnow()


class Company(Base):
    __tablename__ = "company"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)
    priority_weights_json: Mapped[str | None] = mapped_column(Text)


class Client(Base):
    __tablename__ = "client"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"))
    name: Mapped[str] = mapped_column(String)
    whatsapp_number: Mapped[str | None] = mapped_column(String, unique=True)
    email: Mapped[str | None] = mapped_column(String)


class Shipment(Base):
    __tablename__ = "shipment"
    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String, unique=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("client.id"))
    cargo_type: Mapped[str] = mapped_column(String, default="general")
    product: Mapped[str | None] = mapped_column(String)
    origin_port: Mapped[str | None] = mapped_column(String)
    dest_port: Mapped[str | None] = mapped_column(String)
    dest_country: Mapped[str | None] = mapped_column(String)
    incoterm: Mapped[str | None] = mapped_column(String)
    currency: Mapped[str | None] = mapped_column(String)
    filing_deadline: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String, default="awaiting_documents")
    priority_score: Mapped[float | None] = mapped_column(Float)
    priority_level: Mapped[str | None] = mapped_column(String)
    priority_factors_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ShipmentField(Base):
    """The verified record. status: unverified | verified | approved."""
    __tablename__ = "shipment_field"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipment.id"))
    field_key: Mapped[str] = mapped_column(String)
    value: Mapped[str | None] = mapped_column(Text)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("document.id"))
    status: Mapped[str] = mapped_column(String, default="unverified")
    updated_by: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Document(Base):
    """channel: web|whatsapp|email|generated. status: uploaded|extracting|extracted|failed."""
    __tablename__ = "document"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipment.id"))
    doc_type: Mapped[str] = mapped_column(String, default="OTHER")
    source_format: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String, default="web")
    file_path: Mapped[str] = mapped_column(String)
    sha256: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("document.id"))
    status: Mapped[str] = mapped_column(String, default="uploaded")
    progress: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    classification_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    type_override: Mapped[bool] = mapped_column(Boolean, default=False)
    held: Mapped[bool] = mapped_column(Boolean, default=False)  # suspected wrong shipment; excluded from checks
    hold_json: Mapped[str | None] = mapped_column(Text)  # desk-only: reasons, likely match, clearance
    text_content: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ExtractedField(Base):
    __tablename__ = "extracted_field"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id"))
    field_key: Mapped[str] = mapped_column(String)
    raw_value: Mapped[str | None] = mapped_column(Text)
    normalized_value: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    page: Mapped[int | None] = mapped_column(Integer)
    confidence_detail: Mapped[str | None] = mapped_column(Text)
    source_kind: Mapped[str | None] = mapped_column(String)
    bbox_json: Mapped[str | None] = mapped_column(Text)
    source_snippet: Mapped[str | None] = mapped_column(Text)
    verified_by: Mapped[str | None] = mapped_column(String)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)


class Issue(Base):
    """kind: mismatch|missing_field|missing_document. severity: high|medium|low.
    status: open|fix_suggested|pending_approval|resolved|dismissed."""
    __tablename__ = "issue"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipment.id"))
    issue_key: Mapped[str | None] = mapped_column(String)
    required_doc_type: Mapped[str | None] = mapped_column(String)
    majority_value: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String)
    field_key: Mapped[str | None] = mapped_column(String)
    document_ids_json: Mapped[str | None] = mapped_column(Text)
    values_json: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String, default="low")
    inr_impact: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String, default="open")
    suggested_value: Mapped[str | None] = mapped_column(Text)
    suggestion_document_id: Mapped[int | None] = mapped_column(ForeignKey("document.id"))
    suggestion_reason: Mapped[str | None] = mapped_column(Text)
    suggestion_method: Mapped[str | None] = mapped_column(String)
    resolution_json: Mapped[str | None] = mapped_column(Text)
    decision_hash: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Approval(Base):
    __tablename__ = "approval"
    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("issue.id"))
    field_key: Mapped[str] = mapped_column(String)
    before_value: Mapped[str | None] = mapped_column(Text)
    after_value: Mapped[str | None] = mapped_column(Text)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("document.id"))
    values_hash: Mapped[str | None] = mapped_column(String)
    requested_by: Mapped[str | None] = mapped_column(String)
    inr_impact: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String, default="pending")
    decided_by: Mapped[str | None] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class RuleVersion(Base):
    __tablename__ = "rule_version"
    id: Mapped[int] = mapped_column(primary_key=True)
    scheme: Mapped[str] = mapped_column(String)
    hs_prefix: Mapped[str] = mapped_column(String)
    rate_pct: Mapped[float] = mapped_column(Float)
    cap_per_unit: Mapped[float | None] = mapped_column(Float)
    cap_uqc: Mapped[str | None] = mapped_column(String)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    source_ref: Mapped[str | None] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(String)


class CargoRequirement(Base):
    # docs/04 lists no PK; SQLAlchemy needs one, so the pair is the composite key.
    __tablename__ = "cargo_requirement"
    cargo_type: Mapped[str] = mapped_column(String, primary_key=True)
    required_doc_type: Mapped[str] = mapped_column(String, primary_key=True)
    regulatory: Mapped[bool] = mapped_column(Boolean, default=False)


class Message(Base):
    __tablename__ = "message"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("client.id"))
    shipment_id: Mapped[int | None] = mapped_column(ForeignKey("shipment.id"))
    channel: Mapped[str] = mapped_column(String)
    direction: Mapped[str] = mapped_column(String)  # in | out
    body: Mapped[str | None] = mapped_column(Text)
    attachment_document_id: Mapped[int | None] = mapped_column(ForeignKey("document.id"))
    wa_message_id: Mapped[str | None] = mapped_column(String, unique=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AuditEvent(Base):
    """Insert only; UPDATE/DELETE are aborted by triggers created in db.init_db()."""
    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    entity: Mapped[str] = mapped_column(String)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    before_json: Mapped[str | None] = mapped_column(Text)
    after_json: Mapped[str | None] = mapped_column(Text)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)


class WhatsAppReceipt(Base):
    __tablename__ = "whatsapp_receipt"
    wa_message_id: Mapped[str] = mapped_column(String, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)


class WhatsAppDelivery(Base):
    __tablename__ = "whatsapp_delivery"
    wa_message_id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String)
    error_code: Mapped[int | None] = mapped_column(Integer)
    error_title: Mapped[str | None] = mapped_column(String)


class TwilioPollState(Base):
    __tablename__ = "twilio_poll_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    watermark: Mapped[datetime] = mapped_column(DateTime)


class ChatContext(Base):
    __tablename__ = "chat_context"
    client_id: Mapped[int] = mapped_column(ForeignKey("client.id"), primary_key=True)
    channel: Mapped[str] = mapped_column(String, primary_key=True)
    shipment_id: Mapped[int | None] = mapped_column(ForeignKey("shipment.id"))
    filename: Mapped[str | None] = mapped_column(String)
    attachment: Mapped[bytes | None] = mapped_column(LargeBinary)


class Notification(Base):
    __tablename__ = "notification"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipment.id"))
    kind: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    body: Mapped[str] = mapped_column(Text)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)
