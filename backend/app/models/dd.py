"""D&D (CR section 4). Shares customers and catalogue with Studio; its transactions are separate tables."""
import uuid
import datetime as dt
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Stamped, user_fk, uuid_pk
from app.models.masters import Customer, Sample

DD_TYPES = ("Customer visit", "Sample dispatch", "Video call", "Phone call", "Exhibition / trade fair")
DD_CONTACT_TYPES = ("Note", "Call", "Email", "Meeting", "WhatsApp")


class DDEngagement(Stamped, Base):
    __tablename__ = "dd_engagements"
    id: Mapped[uuid.UUID] = uuid_pk()
    no: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    customer_snap: Mapped[dict] = mapped_column(JSONB, nullable=False)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    contact: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    purpose: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    notes: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(8), nullable=False, default="Open", index=True)
    created_by_name: Mapped[str] = mapped_column(String(80), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by_name: Mapped[str | None] = mapped_column(String(80))
    close_outcome: Mapped[str | None] = mapped_column(String(500))
    order_ref: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    order_details: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    blacklist_override: Mapped[str | None] = mapped_column(String(500))
    # Current Next Action (history is in the audit log).
    na_text: Mapped[str | None] = mapped_column(String(300))
    na_due: Mapped[dt.date | None] = mapped_column(Date)
    na_owner_id: Mapped[uuid.UUID | None] = user_fk()
    na_owner_name: Mapped[str | None] = mapped_column(String(80))
    na_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    na_set_by_name: Mapped[str | None] = mapped_column(String(80))
    na_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    na_done_by_name: Mapped[str | None] = mapped_column(String(80))
    na_done_note: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    customer: Mapped[Customer] = relationship(lazy="joined")
    samples: Mapped[list["DDSample"]] = relationship(
        lazy="selectin", order_by="DDSample.position",
        primaryjoin="and_(DDEngagement.id == DDSample.engagement_id, DDSample.removed_at.is_(None))", viewonly=True)
    dispatch: Mapped["DDDispatch | None"] = relationship(lazy="selectin", uselist=False)
    contacts: Mapped[list["DDContact"]] = relationship(lazy="selectin", order_by="DDContact.at.desc()")

    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (CheckConstraint("status in ('Open','Closed')", name="status"),)


class DDSample(Stamped, Base):
    __tablename__ = "dd_samples"
    id: Mapped[uuid.UUID] = uuid_pk()
    engagement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dd_engagements.id"), nullable=False, index=True)
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(90), nullable=False)
    type_name: Mapped[str] = mapped_column(String(40), nullable=False)
    unit: Mapped[str] = mapped_column(String(10), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fb_status: Mapped[str] = mapped_column(String(10), nullable=False, default="Pending")
    fb_rating: Mapped[int | None] = mapped_column(SmallInteger)
    fb_interest: Mapped[str | None] = mapped_column(String(20))
    fb_comment: Mapped[str | None] = mapped_column(String(500))
    fb_channel: Mapped[str | None] = mapped_column(String(20))
    fb_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fb_by_name: Mapped[str | None] = mapped_column(String(80))
    sample: Mapped["Sample"] = relationship(lazy="joined", viewonly=True)
    __table_args__ = (
        Index("uq_dd_samples_active_sample", "engagement_id", "sample_id", unique=True, postgresql_where=text("removed_at is null")),
        CheckConstraint("fb_rating is null or fb_rating between 1 and 5", name="fb_rating"),
    )


class DDDispatch(Stamped, Base):
    __tablename__ = "dd_dispatches"
    id: Mapped[uuid.UUID] = uuid_pk()
    engagement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dd_engagements.id"), unique=True, nullable=False)
    courier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("couriers.id"), nullable=False)
    courier_name: Mapped[str] = mapped_column(String(40), nullable=False)
    tracking_no: Mapped[str] = mapped_column(String(30), nullable=False)
    address: Mapped[str] = mapped_column(String(400), nullable=False)
    dispatch_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    delivered_date: Mapped[dt.date | None] = mapped_column(Date)
    fu_due: Mapped[dt.date | None] = mapped_column(Date, index=True)
    fu_days: Mapped[int | None] = mapped_column(Integer)
    fu_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fu_by_name: Mapped[str | None] = mapped_column(String(80))
    fu_outcome: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (Index("uq_dd_dispatches_courier_tracking", "courier_id", "tracking_no", unique=True),)


class DDContact(Base):
    __tablename__ = "dd_contacts"
    id: Mapped[uuid.UUID] = uuid_pk()
    engagement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dd_engagements.id"), nullable=False, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    by_id: Mapped[uuid.UUID | None] = user_fk()
    by_name: Mapped[str] = mapped_column(String(80), nullable=False)
    type: Mapped[str] = mapped_column(String(12), nullable=False)
    note: Mapped[str] = mapped_column(String(1000), nullable=False)
