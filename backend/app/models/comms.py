import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, uuid_pk

EMAIL_KINDS = ("Issue summary", "Reminder", "Corrected issue summary", "New feedback link")


class Email(Base):
    """Outbox. Content is fixed when queued (snapshot), so the log shows exactly what was sent."""
    __tablename__ = "emails"
    id: Mapped[uuid.UUID] = uuid_pk()
    no: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id"), nullable=False, index=True)
    token_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("feedback_tokens.id"))
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    to_addr: Mapped[str] = mapped_column(String(120), nullable=False)
    cc_addr: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    snap: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reminder_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="Queued", index=True)  # Queued | Sent | Failed
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    attempt_log: Mapped[list["EmailAttempt"]] = relationship(lazy="selectin", order_by="EmailAttempt.at")


class EmailAttempt(Base):
    __tablename__ = "email_attempts"
    id: Mapped[uuid.UUID] = uuid_pk()
    email_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("emails.id"), nullable=False, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    auto: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    by_name: Mapped[str] = mapped_column(String(80), nullable=False, default="System")


class AuditLog(Base):
    """Append-only (a database trigger blocks UPDATE and DELETE)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)  # user name, "Customer (feedback link)" or "System"
    entity: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    ref: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    before: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    scope: Mapped[str] = mapped_column(String(10), nullable=False, default="studio")  # studio | dd | admin | auth
    studio_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("studios.id"), index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"), index=True)
    ip: Mapped[str | None] = mapped_column(INET)
    request_id: Mapped[str | None] = mapped_column(String(40))
