"""Who is acting, and what they may do. Every service function takes a Ctx; access is checked here,
in queries, never only in the UI."""
import uuid
from dataclasses import dataclass, field

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.errors import Denied
from app.models import Customer, Studio, User, Visit

PERMS: dict[str, tuple[str, ...]] = {
    "studio.view": ("SA", "STA", "SM"),
    "visit.create": ("SA", "STA", "SM"),
    "customers.view": ("SA", "STA", "SM", "DD"),
    "customers.edit": ("SA", "STA", "SM", "DD"),
    "customers.deactivate": ("SA",),
    "catalogue.view": ("SA", "STA", "SM", "DD"),
    "samples.edit": ("SA", "STA"),
    "studios.edit": ("SA",),
    "users.view": ("SA",),
    "users.edit": ("SA",),
    "issue.correct": ("SA",),
    "issue.void": ("SA",),
    "link.control": ("SA",),
    "feedback.record": ("SA", "STA", "SM"),
    "comms.view": ("SA", "STA"),
    "comms.retry": ("SA", "STA"),
    "audit.view": ("SA", "STA", "SM"),
    "reports.view": ("SA", "STA", "SM"),
    "settings.view": ("SA", "STA", "SM", "DD"),
    "settings.edit": ("SA",),
    "dd.view": ("SA", "DD"),
    "dd.edit": ("SA", "DD"),
    "dd.blacklist": ("SA", "DD"),
    "dd.override": ("SA",),
    "couriers.edit": ("SA",),
}

CUSTOMER_ACTOR = "Customer (feedback link)"
SYSTEM_ACTOR = "System"


@dataclass
class Ctx:
    db: Session
    user: User | None = None
    actor_label: str | None = None  # for customer/system actions
    ip: str | None = None
    request_id: str | None = None
    session_id: uuid.UUID | None = None
    _studio_ids: list[uuid.UUID] | None = field(default=None, repr=False)

    # ---- identity ----
    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user else None

    @property
    def name(self) -> str:
        return self.user.name if self.user else (self.actor_label or SYSTEM_ACTOR)

    @property
    def role(self) -> str | None:
        return self.user.role if self.user else None

    # ---- permissions ----
    def can(self, perm: str) -> bool:
        return bool(self.user) and self.user.role in PERMS.get(perm, ())

    def require(self, perm: str) -> None:
        if not self.can(perm):
            raise Denied("Your role cannot perform this action.")

    # ---- studio scope ----
    def studio_ids(self) -> list[uuid.UUID]:
        if self._studio_ids is None:
            if not self.user or self.user.role == "DD":
                self._studio_ids = []
            elif self.user.role == "SM":
                self._studio_ids = list(self.user.studio_ids)
            else:
                self._studio_ids = list(self.db.scalars(select(Studio.id)))
        return self._studio_ids

    def can_studio(self, studio_id: uuid.UUID) -> bool:
        return studio_id in self.studio_ids()

    # ---- customer scope (Studio Managers see customers linked to their studios) ----
    def customer_filter(self):
        """SQL condition limiting customers to what this user may see, or None for no limit."""
        if not self.user or self.user.role != "SM":
            return None
        ids = self.studio_ids()
        linked_visit = exists().where(Visit.customer_id == Customer.id, Visit.studio_id.in_(ids))
        return Customer.home_studio_id.in_(ids) | (Customer.created_by_id == self.user.id) | linked_visit

    def can_customer(self, c: Customer) -> bool:
        if not self.user:
            return False
        if self.user.role != "SM":
            return True
        ids = self.studio_ids()
        if c.home_studio_id in ids or c.created_by_id == self.user.id:
            return True
        return bool(self.db.scalar(select(exists().where(Visit.customer_id == c.id, Visit.studio_id.in_(ids)))))
