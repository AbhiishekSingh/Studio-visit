"""Application settings, read from environment variables (or a .env file)."""
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="FCV_", extra="ignore")

    env: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://postgres@localhost:5432/fcvisit"

    # Secrets. Both MUST be set to strong random values in production.
    jwt_secret: str = "dev-only-change-me-dev-only-change-me"
    # Fernet key (urlsafe base64, 32 bytes) used to encrypt feedback tokens at rest.
    token_key: str = "Zm9yLWRldmVsb3BtZW50LW9ubHktY2hhbmdlLW1lISE="

    access_token_minutes: int = 15
    refresh_absolute_hours: int = 12
    login_max_failures: int = 5
    login_lock_minutes: int = 15

    # Where the React app lives; used to build customer feedback links and for CORS.
    frontend_url: str = "http://localhost:5173"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    cookie_secure: bool = False  # True in production (HTTPS only)

    # Email delivery over an SMTP relay with STARTTLS (Brevo, or any SMTP relay or company mailbox).
    # Uses the same variable names as the existing ABG Customer Follow-Up app, so one .env serves both:
    #   SMTP_HOST, SMTP_PORT, SMTP_LOGIN, SMTP_PASSWORD, MAIL_FROM_EMAIL, MAIL_FROM_NAME
    # With SMTP_HOST blank, emails are written to the log instead of sent (development, tests).
    email_backend: str = Field("auto", validation_alias=AliasChoices("FCV_EMAIL_BACKEND", "EMAIL_BACKEND"))  # auto | smtp | console
    smtp_host: str = Field("", validation_alias=AliasChoices("SMTP_HOST", "FCV_SMTP_HOST"))
    smtp_port: int = Field(587, validation_alias=AliasChoices("SMTP_PORT", "FCV_SMTP_PORT"))
    smtp_login: str = Field("", validation_alias=AliasChoices("SMTP_LOGIN", "FCV_SMTP_LOGIN", "FCV_SMTP_USER"))
    smtp_password: str = Field("", validation_alias=AliasChoices("SMTP_PASSWORD", "FCV_SMTP_PASSWORD"))
    smtp_starttls: bool = Field(True, validation_alias=AliasChoices("SMTP_STARTTLS", "FCV_SMTP_STARTTLS"))
    mail_from_email: str = Field("", validation_alias=AliasChoices("MAIL_FROM_EMAIL", "FCV_MAIL_FROM_EMAIL"))
    mail_from_name: str = Field("FC Group – Studio Sample Desk", validation_alias=AliasChoices("MAIL_FROM_NAME", "FCV_MAIL_FROM_NAME"))
    # Send right after checkout, correction or a new link, instead of waiting for the next worker run.
    email_send_immediately: bool = True

    @property
    def email_mode(self) -> str:
        """smtp when the relay is fully configured; unconfigured when settings are missing (emails wait in the queue);
        console only when chosen explicitly (tests and local demos: the email is written to the log and counted as sent)."""
        if self.email_backend in ("console", "fail"):
            return self.email_backend
        configured = bool(self.smtp_host and self.smtp_login and self.smtp_password and self.mail_from_email)
        if self.email_backend == "smtp" and not configured:
            raise RuntimeError("EMAIL_BACKEND=smtp but SMTP_HOST, SMTP_LOGIN, SMTP_PASSWORD or MAIL_FROM_EMAIL is missing.")
        return "smtp" if configured else "unconfigured"

    media_dir: str = "media"
    max_photo_bytes: int = 2_000_000

    # Public feedback endpoint rate limit (per client IP, per minute).
    public_rate_per_minute: int = 30

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production:
        weak = {"dev-only-change-me-dev-only-change-me", "Zm9yLWRldmVsb3BtZW50LW9ubHktY2hhbmdlLW1lISE="}
        if s.jwt_secret in weak or s.token_key in weak or len(s.jwt_secret) < 32:
            raise RuntimeError("Set FCV_JWT_SECRET and FCV_TOKEN_KEY to strong values in production.")
        if s.email_mode != "smtp":
            raise RuntimeError("Set SMTP_HOST, SMTP_LOGIN, SMTP_PASSWORD and MAIL_FROM_EMAIL in production.")
        if not s.cookie_secure:
            raise RuntimeError("FCV_COOKIE_SECURE must be true in production.")
    return s
