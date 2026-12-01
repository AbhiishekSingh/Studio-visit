import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger,
                        String, Text, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Stamped, user_fk, uuid_pk
from app.models.masters import Customer, Sample
from app.models.people import Studio

VISIT_STATUSES = ("Draft", "Issued", "Cancelled", "Voided")
FEEDBACK_CHANNELS = ("Phone", "In person", "Email reply", "WhatsApp")
INTERESTS = ("Interested", "Not interested", "Need more info")
PURPOSES = ("Seasonal sourcing", "New collection development", "Follow-up selection", "Walk-in enquiry", "Price negotiation", "Other")


class Visit(Stamped, Base):
    __tablename__ = "visits"
    id: Mapped[uuid.UUID] = uuid_pk()
    no: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    studio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studios.id"), nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    contact: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    remarks: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    visit_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="Draft", index=True)
    created_by_name: Mapped[str] = mapped_column(String(80), nullable=False)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_edited_by_id: Mapped[uuid.UUID | None] = user_fk()
    last_edited_by_name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    last_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Snapshots, so renaming a studio or customer never changes a past visit.
    studio_snap: Mapped[dict] = mapped_column(JSONB, nullable=False)
    customer_snap: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    # Pending-feedback override: who continued, why, and the exact pending lines.
    override: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(60))
    cancel_remarks: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_name: Mapped[str | None] = mapped_column(String(80))
    void_reason: Mapped[str | None] = mapped_column(String(500))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by_name: Mapped[str | None] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    studio: Mapped[Studio] = relationship(lazy="joined")
    customer: Mapped[Customer] = relationship(lazy="joined")
    # Active lines (removed lines stay in the table for history).
    lines: Mapped[list["VisitLine"]] = relationship(
        lazy="selectin", order_by="VisitLine.position", viewonly=True,
        primaryjoin="and_(Visit.id == VisitLine.visit_id, VisitLine.removed_at.is_(None))")
    all_lines: Mapped[list["VisitLine"]] = relationship(back_populates="visit", lazy="select", order_by="VisitLine.position")
    issue: Mapped["Issue | None"] = relationship(back_populates="visit", lazy="selectin", uselist=False)

    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (CheckConstraint(f"status in {VISIT_STATUSES}", name="status"),)


class VisitLine(Stamped, Base):
    __tablename__ = "visit_lines"
    id: Mapped[uuid.UUID] = uuid_pk()
    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visits.id"), nullable=False, index=True)
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Sample snapshot, refreshed at checkout and frozen afterwards.
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(90), nullable=False)
    type_name: Mapped[str] = mapped_column(String(40), nullable=False)
    unit: Mapped[str] = mapped_column(String(10), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    added_in_version: Mapped[int | None] = mapped_column(Integer)
    # Lines are never deleted: cart removals and corrections only mark them removed.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by_name: Mapped[str | None] = mapped_column(String(80))
    removed_in_version: Mapped[int | None] = mapped_column(Integer)
    # Feedback on this line.
    fb_status: Mapped[str] = mapped_column(String(10), nullable=False, default="Pending")
    fb_rating: Mapped[int | None] = mapped_column(SmallInteger)
    fb_interest: Mapped[str | None] = mapped_column(String(20))
    fb_comment: Mapped[str | None] = mapped_column(String(500))
    fb_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fb_source: Mapped[str | None] = mapped_column(String(10))  # customer | staff
    fb_channel: Mapped[str | None] = mapped_column(String(20))
    fb_by_name: Mapped[str | None] = mapped_column(String(80))
    fb_customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"))

    visit: Mapped[Visit] = relationship(back_populates="all_lines")
    sample: Mapped["Sample"] = relationship(lazy="joined", viewonly=True)
    __table_args__ = (
        Index("uq_visit_lines_active_sample", "visit_id", "sample_id", unique=True, postgresql_where=text("removed_at is null")),
        CheckConstraint("fb_status in ('Pending','Received')", name="fb_status"),
        CheckConstraint("fb_rating is null or fb_rating between 1 and 5", name="fb_rating"),
        CheckConstraint("qty > 0", name="qty_positive"),
    )


class Issue(Base):
    """The locked result of checkout: one Sample Issue Note per visit, with versions."""
    __tablename__ = "issues"
    id: Mapped[uuid.UUID] = uuid_pk()
    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visits.id"), unique=True, nullable=False)
    no: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    issued_by_id: Mapped[uuid.UUID | None] = user_fk()
    issued_by_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    corrected_by_name: Mapped[str | None] = mapped_column(String(80))
    # Schedule frozen when the link is created; later settings changes do not move it.
    link_days: Mapped[int] = mapped_column(Integer, nullable=False)
    reminder_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False)
    reminders_sent: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=list)
    last_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    visit: Mapped[Visit] = relationship(back_populates="issue")
    versions: Mapped[list["IssueVersion"]] = relationship(lazy="selectin", order_by="IssueVersion.version")
    tokens: Mapped[list["FeedbackToken"]] = relationship(lazy="selectin", order_by="FeedbackToken.created_at")

    @property
    def token(self) -> "FeedbackToken | None":
        cur = [t for t in self.tokens if t.current]
        return cur[0] if cur else None


class IssueVersion(Base):
    __tablename__ = "issue_versions"
    id: Mapped[uuid.UUID] = uuid_pk()
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    by_id: Mapped[uuid.UUID | None] = user_fk()
    by_name: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_snap: Mapped[dict] = mapped_column(JSONB, nullable=False)
    studio_snap: Mapped[dict] = mapped_column(JSONB, nullable=False)
    lines: Mapped[list] = mapped_column(JSONB, nullable=False)
    __table_args__ = (Index("uq_issue_versions_issue_version", "issue_id", "version", unique=True),)


class FeedbackToken(Base):
    """Customer feedback link. Looked up by an HMAC of the token; the token itself is stored encrypted
    only so reminder emails can repeat the same link."""
    __tablename__ = "feedback_tokens"
    id: Mapped[uuid.UUID] = uuid_pk()
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_enc: Mapped[str] = mapped_column(Text, nullable=False)
    current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(30))  # revoked | replaced | voided | customer_changed
    __table_args__ = (Index("uq_feedback_tokens_current", "issue_id", unique=True, postgresql_where=text("current")),)
