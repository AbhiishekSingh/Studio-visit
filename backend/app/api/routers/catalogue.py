import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.api import serial
from app.api.deps import ready_ctx
from app.core.config import get_settings
from app.core.errors import Invalid
from app.services import catalogue
from app.services.context import Ctx

router = APIRouter(tags=["catalogue"])


class TypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=40)
    unit: str
    step: Decimal
    max_qty: Decimal


class SampleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=20)
    name: str = Field(max_length=90)
    type_id: uuid.UUID
    collection: str = ""
    season: str = ""
    composition: str = ""
    gsm: int | None = None
    colour: str = "#cccccc"
    colour_name: str = ""
    weave: str = ""


class ActiveIn(BaseModel):
    active: bool


@router.get("/sample-types")
def types(c: Ctx = Depends(ready_ctx)):
    return [serial.sample_type(t) for t in catalogue.list_types(c)]


@router.post("/sample-types", status_code=201)
def create_type(body: TypeIn, c: Ctx = Depends(ready_ctx)):
    return serial.sample_type(catalogue.save_type(c, body.model_dump()))


@router.put("/sample-types/{type_id}")
def update_type(type_id: uuid.UUID, body: TypeIn, c: Ctx = Depends(ready_ctx)):
    return serial.sample_type(catalogue.save_type(c, body.model_dump(), type_id))


@router.post("/sample-types/{type_id}/active")
def type_active(type_id: uuid.UUID, body: ActiveIn, c: Ctx = Depends(ready_ctx)):
    return serial.sample_type(catalogue.set_type_active(c, type_id, body.active))


@router.get("/samples")
def samples(q: str = "", type_id: uuid.UUID | None = None, season: str = "", status: str = "Active", limit: int = 50, offset: int = 0,
            c: Ctx = Depends(ready_ctx)):
    active = {"Active": True, "Inactive": False}.get(status)
    rows, total = catalogue.list_samples(c, q, type_id, season, active, limit, offset)
    return {"items": [serial.sample(s) for s in rows], "total": total}


@router.get("/samples/{sample_id}")
def sample(sample_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return serial.sample(catalogue.get_sample(c, sample_id))


@router.post("/samples", status_code=201)
def create_sample(body: SampleIn, c: Ctx = Depends(ready_ctx)):
    return serial.sample(catalogue.save_sample(c, body.model_dump()))


@router.put("/samples/{sample_id}")
def update_sample(sample_id: uuid.UUID, body: SampleIn, c: Ctx = Depends(ready_ctx)):
    return serial.sample(catalogue.save_sample(c, body.model_dump(), sample_id))


@router.post("/samples/{sample_id}/active")
def sample_active(sample_id: uuid.UUID, body: ActiveIn, c: Ctx = Depends(ready_ctx)):
    return serial.sample(catalogue.set_sample_active(c, sample_id, body.active))


@router.post("/samples/{sample_id}/photo")
async def sample_photo(sample_id: uuid.UUID, file: UploadFile = File(...), c: Ctx = Depends(ready_ctx)):
    data = await file.read(get_settings().max_photo_bytes + 1)
    if not data:
        raise Invalid("Choose a photo to upload.")
    return serial.sample(catalogue.save_photo(c, sample_id, data))
