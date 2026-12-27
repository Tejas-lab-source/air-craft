"""Errors that reach the browser, always in the shape of PROJECT.md section 8.5."""

from collections.abc import Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from aircraft.contracts.events import ErrorReply


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, field: str | None = None) -> None:
        self.status = status
        self.reply = ErrorReply(error=error, field=field, message=message)
        super().__init__(message)


def field_path(location: Sequence[int | str]) -> str | None:
    """("pilots", "A", "model_id") becomes "pilots.A.model_id"."""
    path = ""
    for part in location:
        path += f"[{part}]" if isinstance(part, int) else f".{part}" if path else part
    return path or None


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def known_error(_: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(error.reply.model_dump(), error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        # The first part only says where it was found: in the body, the path or the query.
        reply = ErrorReply(
            error="invalid_request", field=field_path(first["loc"][1:]), message=first["msg"]
        )
        return JSONResponse(reply.model_dump(), 422)
