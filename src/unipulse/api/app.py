import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response

from unipulse.api.dependencies import ApiServices, ServiceUnavailable
from unipulse.api.mcp import RpcFault, mcp_openapi, rpc_error
from unipulse.api.mcp import router as mcp_router
from unipulse.api.middleware import IngressError, SecurityMiddleware
from unipulse.api.rate_limit import RateLimitExceeded
from unipulse.api.routes import health_router, router
from unipulse.api.telegram import TelegramDispatcher, TelegramSecretMiddleware, telegram_openapi
from unipulse.api.telegram import router as telegram_router
from unipulse.auth import AuthenticationError
from unipulse.config import Settings
from unipulse.db import DatabaseBusyError, SchemaVersionError
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import ApiError, ApiErrorResponse
from unipulse.rag.contracts import RetrievalError
from unipulse.rag.ingest import IngestError
from unipulse.rag.providers import ProviderError
from unipulse.rag.service import AnswerUnavailable
from unipulse.telemetry import TraceContextConflict


def error_response(
    request: Request, status: int, code: str, message: str, *, headers: dict[str, str] | None = None
) -> JSONResponse:
    if request.url.path == "/mcp":
        return rpc_error(
            request,
            RpcFault(-32603 if status == 500 else 1000 + status, message, status),
            headers=headers,
        )
    value: object = getattr(request.state, "trace_id", None)
    trace_id = value if isinstance(value, str) else uuid4().hex
    payload = ApiErrorResponse(error=ApiError(code=code, message=message, trace_id=trace_id))
    return JSONResponse(
        payload.model_dump(mode="json"),
        status_code=status,
        headers={"Cache-Control": "private, no-store", **(headers or {})},
    )


async def handle_error(request: Request, error: Exception) -> Response:
    if isinstance(error, TraceContextConflict):
        return error_response(request, 400, "trace_context_conflict", "Conflicting trace context.")
    if isinstance(error, RpcFault):
        return rpc_error(request, error)
    if isinstance(error, RateLimitExceeded):
        return error_response(
            request,
            429,
            "rate_limited",
            "Request limit reached.",
            headers={"Retry-After": str(error.retry_after)},
        )
    if isinstance(error, IngressError):
        if request.url.path == "/mcp" and error.code in ("ambiguous_headers", "invalid_headers"):
            return rpc_error(request, RpcFault(-32020, "Header mismatch"))
        messages = {
            400: "Invalid request.",
            403: "Request origin is not allowed.",
            413: "Request body is too large.",
            415: "JSON content type required.",
            429: "Request limit reached.",
            503: "Configured service unavailable.",
        }
        return error_response(
            request,
            error.status,
            error.code,
            messages[error.status],
            headers={"Retry-After": str(error.retry_after)} if error.status == 429 else None,
        )
    if isinstance(error, AuthenticationError):
        return error_response(
            request,
            error.status_code,
            error.code.value,
            str(error),
            headers={"WWW-Authenticate": "Bearer"} if error.status_code == 401 else None,
        )
    if isinstance(error, RequestValidationError):
        malformed = any(item.get("type") == "json_invalid" for item in error.errors())
        return error_response(
            request,
            400 if malformed else 422,
            "malformed_json" if malformed else "validation_failed",
            "Malformed JSON." if malformed else "Invalid input.",
        )
    if isinstance(error, ValidationError):
        return error_response(request, 422, "validation_failed", "Invalid input.")
    if isinstance(error, DatabaseBusyError):
        return error_response(request, 503, "service_unavailable", "Local storage unavailable.")
    if isinstance(error, DomainError):
        statuses = {
            ErrorCode.VALIDATION: 422,
            ErrorCode.CONFIGURATION: 503,
            ErrorCode.UNAUTHENTICATED: 401,
            ErrorCode.FORBIDDEN: 403,
            ErrorCode.NOT_FOUND: 404,
            ErrorCode.CONFLICT: 409,
        }
        status = statuses[error.code]
        return error_response(
            request,
            status,
            error.code.value,
            str(error),
            headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
        )
    if isinstance(error, (AnswerUnavailable, ProviderError, RetrievalError)):
        return error_response(request, 503, error.code.value, "Configured service unavailable.")
    if isinstance(
        error,
        (
            ServiceUnavailable,
            DatabaseBusyError,
            SchemaVersionError,
            sqlite3.Error,
            OSError,
            IngestError,
        ),
    ):
        return error_response(
            request, 503, "service_unavailable", "Configured service unavailable."
        )
    if isinstance(error, HTTPException):
        codes = {404: "not_found", 405: "method_not_allowed", 415: "unsupported_media_type"}
        headers = (
            {"Allow": error.headers["Allow"]}
            if error.headers and "Allow" in error.headers
            else None
        )
        return error_response(
            request,
            error.status_code,
            codes.get(error.status_code, "request_failed"),
            "Request could not be completed.",
            headers=headers,
        )
    return error_response(request, 500, "internal_error", "Internal service error.")


def create_app(
    settings: Settings | None = None,
    *,
    services_factory: Callable[[Settings], ApiServices] = ApiServices,
    telegram_factory: Callable[[ApiServices], TelegramDispatcher] = TelegramDispatcher,
) -> FastAPI:
    config = settings if settings is not None else Settings.load()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logging.getLogger("uvicorn.access").disabled = True
        services = await asyncio.to_thread(services_factory, config)
        application.state.services = services
        dispatcher: TelegramDispatcher | None = None
        try:
            try:
                await services.run(services.database.initialize)
            except (sqlite3.Error, OSError, SchemaVersionError, DatabaseBusyError):
                # Keep liveness available; readiness and business routes disclose failure safely.
                services.startup_failed = True
            if config.telegram_bot_token.get_secret_value() and not services.startup_failed:
                dispatcher = telegram_factory(services)
                await dispatcher.start()
            application.state.telegram = dispatcher
            yield
        finally:
            if dispatcher is not None:
                await dispatcher.close()
            application.state.telegram = None
            await services.close()
            application.state.services = None

    application = _SecurityApplication(
        title="UniPulse REST API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    for kind in (
        AuthenticationError,
        RequestValidationError,
        ValidationError,
        DomainError,
        AnswerUnavailable,
        ProviderError,
        RetrievalError,
        ServiceUnavailable,
        DatabaseBusyError,
        SchemaVersionError,
        sqlite3.Error,
        OSError,
        IngestError,
        HTTPException,
        RpcFault,
        Exception,
    ):
        application.add_exception_handler(kind, handle_error)

    application.include_router(health_router)
    application.include_router(router)
    application.include_router(mcp_router)
    application.include_router(telegram_router)
    application.add_middleware(SecurityMiddleware, settings=config, error_handler=handle_error)
    application.add_middleware(
        TelegramSecretMiddleware, settings=config, error_handler=handle_error
    )
    return application


def _security_openapi(schema: dict[str, object]) -> dict[str, object]:
    paths: object = schema.get("paths")
    if isinstance(paths, dict):
        for path, item in paths.items():
            if not isinstance(item, dict):
                continue
            for operation in item.values():
                if not isinstance(operation, dict):
                    continue
                responses: object = operation.get("responses")
                if not isinstance(responses, dict):
                    continue
                for status in (400, 403, 413, 415, 429, 503):
                    responses.setdefault(
                        str(status),
                        {
                            "description": "Ingress or service rejection",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ApiErrorResponse"}
                                }
                            },
                        },
                    )
                responses["429"]["headers"] = {
                    "Retry-After": {"schema": {"type": "integer", "minimum": 1}}
                }
                if path == "/health/ready":
                    responses["503"]["content"] = {
                        "application/json": {
                            "schema": {
                                "oneOf": [
                                    {"$ref": "#/components/schemas/Readiness"},
                                    {"$ref": "#/components/schemas/ApiErrorResponse"},
                                ]
                            }
                        }
                    }
                for response in responses.values():
                    if not isinstance(response, dict):
                        continue
                    response_headers: object = response.setdefault("headers", {})
                    if isinstance(response_headers, dict):
                        response_headers.setdefault(
                            "traceparent",
                            {
                                "schema": {
                                    "type": "string",
                                    "pattern": "^00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]$",
                                }
                            },
                        )
                        response_headers.setdefault(
                            "Cache-Control",
                            {"schema": {"type": "string", "const": "private, no-store"}},
                        )
    mcp_openapi(schema)
    telegram_openapi(schema)
    return schema


class _SecurityApplication(FastAPI):
    def openapi(self) -> dict[str, object]:
        schema: dict[str, object] = super().openapi()
        return _security_openapi(schema)
