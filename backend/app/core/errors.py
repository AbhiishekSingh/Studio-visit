"""Domain errors. Services raise these; the API turns them into JSON responses."""


class AppError(Exception):
    status = 400
    code = "error"

    def __init__(self, message: str | list[str], code: str | None = None, **extra):
        self.messages = message if isinstance(message, list) else [message]
        super().__init__(" ".join(self.messages))
        if code:
            self.code = code
        self.extra = extra


class Invalid(AppError):
    status = 422
    code = "invalid"


class Denied(AppError):
    status = 403
    code = "denied"

    def __init__(self, message: str = "You do not have access to this record.", code: str | None = None, **extra):
        super().__init__(message, code, **extra)


class NotFound(AppError):
    status = 404
    code = "not_found"


class Conflict(AppError):
    status = 409
    code = "conflict"

    def __init__(self, message: str = "This record was changed by someone else. Reload it and try again.", code: str | None = None, **extra):
        super().__init__(message, code, **extra)


class Unauthorized(AppError):
    status = 401
    code = "unauthorized"


class TooMany(AppError):
    status = 429
    code = "rate_limited"
