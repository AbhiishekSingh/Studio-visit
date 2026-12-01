from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api import serial
from app.api.deps import ctx, public_ctx
from app.core.config import get_settings
from app.services import auth as auth_svc
from app.services.context import Ctx

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "fcv_refresh"


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=120)
    password: str = Field(max_length=200)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


def _set_cookie(resp: Response, value: str):
    s = get_settings()
    resp.set_cookie(COOKIE, value, httponly=True, secure=s.cookie_secure, samesite="strict", path="/api/auth",
                    max_age=s.refresh_absolute_hours * 3600)


def _out(resp: Response, r: dict) -> dict:
    """Access token in the body (keep it in memory); refresh token only in an httpOnly cookie."""
    _set_cookie(resp, r["refresh_token"])
    return {"access_token": r["access_token"], "token_type": "bearer", "expires_in": get_settings().access_token_minutes * 60,
            "must_change_password": r["must_change_password"]}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, c: Ctx = Depends(public_ctx)):
    return _out(response, auth_svc.login(c, body.email, body.password, request.headers.get("user-agent")))


@router.post("/refresh")
def refresh(request: Request, response: Response, c: Ctx = Depends(public_ctx)):
    return _out(response, auth_svc.refresh(c, request.cookies.get(COOKIE), request.headers.get("user-agent")))


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, c: Ctx = Depends(public_ctx)):
    auth_svc.logout(c, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/api/auth")


@router.get("/me")
def me(c: Ctx = Depends(ctx)):
    return serial.me(c)


@router.post("/change-password", status_code=204)
def change_password(body: PasswordIn, c: Ctx = Depends(ctx)):
    auth_svc.change_password(c, body.current_password, body.new_password)
