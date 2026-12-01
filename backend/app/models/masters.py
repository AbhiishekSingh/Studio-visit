import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Stamped, user_fk, uuid_pk
from app.models.people import Studio


class Customer(Stamped, Base):
    """One customer master shared by Studio and D&D."""
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    company: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    email_norm: Mapped[str] = mapped_column(String(120), nullable=False, default="", index=True)
    mobile: Mapped[str] = mapped_column(String(20), nullable=False)
    mobile_norm: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    home_studio_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("studios.id"), index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    duplicate_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # D&D status (CR 4): Active or Blacklisted with category A/B/C.
    dd_status: Mapped[str] = mapped_column(String(12), nullable=False, default="Active")
    bl_category: Mapped[str | None] = mapped_column(String(1))
    bl_reason: Mapped[str | None] = mapped_column(Text)
    bl_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bl_by_id: Mapped[uuid.UUID | None] = user_fk()
    bl_by_name: Mapped[str | None] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    home_studio: Mapped[Studio | None] = relationship(lazy="joined")
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        CheckConstraint("dd_status in ('Active','Blacklisted')", name="dd_status"),
        CheckConstraint("(dd_status = 'Active') or (bl_category in ('A','B','C'))", name="bl_category"),
    )


class SampleType(Stamped, Base):
    __tablename__ = "sample_types"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    unit: Mapped[str] = mapped_column(String(10), nullable=False)
    step: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    max_qty: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    __table_args__ = (CheckConstraint("step > 0 and max_qty >= step", name="qty_rules"),)


class Sample(Stamped, Base):
    __tablename__ = "samples"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(90), nullable=False)
    type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sample_types.id"), nullable=False, index=True)
    collection: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    season: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    composition: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    gsm: Mapped[int | None] = mapped_column(Integer)
    colour: Mapped[str] = mapped_column(String(7), nullable=False, default="#cccccc")
    colour_name: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    weave: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    image_path: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    type: Mapped[SampleType] = relationship(lazy="joined")


class Courier(Stamped, Base):
    __tablename__ = "couriers"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    # Tracking page; may contain {tracking}, replaced by the tracking number.
    url: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict | list | int | bool | str] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by_id: Mapped[uuid.UUID | None] = user_fk()


class Counter(Base):
    """Gap-free document numbers (visit, issue note, D&D, email), incremented atomically."""
    __tablename__ = "counters"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
