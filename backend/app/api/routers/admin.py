"""Studios, users, settings, couriers (masters managed by Super Admin)."""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api import serial
from app.api.deps import ready_ctx
from app.services import admin, catalogue
from app.services import emails as email_svc
from app.services import settings as settings_svc
from app.services.context import Ctx

router = APIRouter(tags=["admin"])


class StudioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field("", max_length=4)
    name: str = Field(max_length=80)
    city: str = Field(max_length=60)
    timezone: str = Field("Asia/Kolkata", max_length=40)


class UserIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=80)
    email: str = Field(max_length=120)
    role: str
    studio_ids: list[uuid.UUID] = []


class ActiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    link_days: int
    reminder_days: list[int]
    session_minutes: int
    max_back_days: int
    require_override_reason: bool = False
    auto_retry_max: int
    log_views: bool = True
    dd_follow_up_days: int


class CourierIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=40)
    url: str = Field("", max_length=300)


# ---- studios ----
@router.get("/studios")
def studios(c: Ctx = Depends(ready_ctx)):
    return [serial.studio(s) for s in admin.list_studios(c)]


@router.post("/studios", status_code=201)
def create_studio(body: StudioIn, c: Ctx = Depends(ready_ctx)):
    return serial.studio(admin.save_studio(c, body.model_dump()))


@router.put("/studios/{studio_id}")
def update_studio(studio_id: uuid.UUID, body: StudioIn, c: Ctx = Depends(ready_ctx)):
    return serial.studio(admin.save_studio(c, body.model_dump(), studio_id))


@router.post("/studios/{studio_id}/active")
def studio_active(studio_id: uuid.UUID, body: ActiveIn, c: Ctx = Depends(ready_ctx)):
    return serial.studio(admin.set_studio_active(c, studio_id, body.active))


# ---- users ----
@router.get("/users")
def users(c: Ctx = Depends(ready_ctx)):
    return [serial.user(u) for u in admin.list_users(c)]


@router.get("/users/owners")
def dd_owners(c: Ctx = Depends(ready_ctx)):
    """Active users who can own a D&D next action."""
    c.require("dd.edit")
    from sqlalchemy import select
    from app.models import User
    return [{"id": str(u.id), "name": u.name} for u in c.db.scalars(select(User).where(User.active, User.role.in_(("SA", "DD"))).order_by(User.name))]


@router.post("/users", status_code=201)
def create_user(body: UserIn, c: Ctx = Depends(ready_ctx)):
    u, temp = admin.create_user(c, body.model_dump())
    return {**serial.user(u), "temporary_password": temp}


@router.put("/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserIn, c: Ctx = Depends(ready_ctx)):
    return serial.user(admin.update_user(c, user_id, body.model_dump()))


@router.post("/users/{user_id}/active")
def user_active(user_id: uuid.UUID, body: ActiveIn, c: Ctx = Depends(ready_ctx)):
    return serial.user(admin.set_user_active(c, user_id, body.active))


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return {"temporary_password": admin.reset_password(c, user_id)}


# ---- settings ----
@router.get("/settings")
def get_settings_(c: Ctx = Depends(ready_ctx)):
    c.require("settings.view")
    return settings_svc.get_all(c.db)


@router.put("/settings")
def put_settings(body: SettingsIn, c: Ctx = Depends(ready_ctx)):
    return settings_svc.save(c, body.model_dump())


# ---- couriers ----
@router.get("/couriers")
def couriers(c: Ctx = Depends(ready_ctx)):
    c.require("dd.view")
    return [serial.courier(x) for x in catalogue.list_couriers(c)]


@router.post("/couriers", status_code=201)
def create_courier(body: CourierIn, c: Ctx = Depends(ready_ctx)):
    return serial.courier(catalogue.save_courier(c, body.model_dump()))


@router.put("/couriers/{courier_id}")
def update_courier(courier_id: uuid.UUID, body: CourierIn, c: Ctx = Depends(ready_ctx)):
    return serial.courier(catalogue.save_courier(c, body.model_dump(), courier_id))


@router.post("/couriers/{courier_id}/active")
def courier_active(courier_id: uuid.UUID, body: ActiveIn, c: Ctx = Depends(ready_ctx)):
    return serial.courier(catalogue.set_courier_active(c, courier_id, body.active))


# ---- jobs (normally run by cron; Admins can trigger them) ----
@router.post("/jobs/reminders")
def run_reminders(c: Ctx = Depends(ready_ctx)):
    c.require("comms.retry")
    r = email_svc.run_reminders(c.db)
    return {**r, **email_svc.send_due(c.db)}
