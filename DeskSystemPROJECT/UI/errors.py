from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from DeskSystemPROJECT.Domain.errors import (
    Conflict,
    DeskNotFound,
    DomainError,
    Forbidden,
    GatewayOutcomeUnknown,
    GatewayRejected,
    GatewayUnavailable,
    Invalid,
    NotFound,
    Unauthorized,
)


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _domain_handler(status: int):
    def handle(_: Request, error: DomainError) -> JSONResponse:
        return error_response(status, error.code, error.message)

    return handle


def _gateway_handler(status: int, message: str):
    # The gateway's own message may name the simulator; clients get a fixed text.
    def handle(_: Request, error: DomainError) -> JSONResponse:
        return error_response(status, error.code, message)

    return handle


def _validation_handler(_: Request, error: RequestValidationError) -> JSONResponse:
    problems = [
        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}" for item in error.errors()
    ]
    return error_response(422, "invalid_request", "; ".join(problems) or "Invalid request.")


def _http_handler(_: Request, error: HTTPException) -> JSONResponse:
    codes = {404: "not_found", 405: "method_not_allowed"}
    return error_response(error.status_code, codes.get(error.status_code, "http_error"), str(error.detail))


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(Invalid, _domain_handler(422))
    app.add_exception_handler(Unauthorized, _domain_handler(401))
    app.add_exception_handler(Forbidden, _domain_handler(403))
    app.add_exception_handler(NotFound, _domain_handler(404))
    app.add_exception_handler(Conflict, _domain_handler(409))
    app.add_exception_handler(DeskNotFound, _gateway_handler(404, "Desk not found."))
    app.add_exception_handler(GatewayUnavailable, _gateway_handler(503, "Desk system unreachable."))
    app.add_exception_handler(GatewayRejected, _gateway_handler(502, "Desk system rejected the request."))
    app.add_exception_handler(
        GatewayOutcomeUnknown, _gateway_handler(502, "Desk system did not confirm the request.")
    )
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(HTTPException, _http_handler)
