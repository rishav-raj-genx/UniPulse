import ipaddress
import re
from collections.abc import Awaitable, Callable
from functools import partial
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import SecretStr
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from unipulse.api.dependencies import ApiServices
from unipulse.api.rate_limit import DeferredAdmission, RequestKind, http_buckets
from unipulse.auth import AuthenticationError, verify_token
from unipulse.config import HTTP_BODY_MAX_BYTES, Settings
from unipulse.models import Principal
from unipulse.telemetry import ParentPolicy, SpanContext

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
ALLOWED_HEADERS = frozenset(
    {
        "authorization",
        "content-type",
        "traceparent",
        "mcp-protocol-version",
        "mcp-method",
        "mcp-name",
    }
)
EXPOSE_HEADERS = "Retry-After, traceparent, Content-Disposition"
COMMON_BROWSER_HEADERS = frozenset(
    {
        "host",
        "origin",
        "accept",
        "accept-language",
        "accept-encoding",
        "content-length",
        "transfer-encoding",
        "connection",
        "user-agent",
        "referer",
        "cache-control",
        "pragma",
        "priority",
        "dnt",
        "sec-gpc",
        "sec-fetch-site",
        "sec-fetch-mode",
        "sec-fetch-dest",
        "sec-fetch-user",
        "sec-ch-ua",
        "sec-ch-ua-mobile",
        "sec-ch-ua-platform",
        "upgrade-insecure-requests",
        "x-forwarded-for",
        "x-forwarded-host",
        "x-forwarded-proto",
    }
)
SINGLE_HEADERS = frozenset(
    {
        "host",
        "origin",
        "authorization",
        "content-type",
        "content-length",
        "content-encoding",
        "transfer-encoding",
        "traceparent",
        "forwarded",
        "x-forwarded-for",
        "x-forwarded-host",
        "x-forwarded-proto",
        "mcp-protocol-version",
        "mcp-method",
        "mcp-name",
        "access-control-request-method",
        "access-control-request-headers",
    }
)
AUTH_PATHS = frozenset({"/api/v1/auth/student", "/api/v1/auth/cr", "/api/v1/auth/faculty"})


class IngressError(Exception):
    def __init__(self, status: int, code: str, *, retry_after: int = 0) -> None:
        self.status = status
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


def request_headers(scope: Scope) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw_name, raw_value in scope.get("headers", []):
        try:
            name = raw_name.decode("ascii").lower()
            value = raw_value.decode("ascii")
        except UnicodeError:
            raise IngressError(400, "invalid_headers") from None
        if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9a-z-]+", name) or any(
            ord(c) < 32 and c != "\t" or ord(c) == 127 for c in value
        ):
            raise IngressError(400, "invalid_headers")
        if name in SINGLE_HEADERS and name in headers:
            raise IngressError(400, "ambiguous_headers")
        headers[name] = value
    return headers


def validate_host(host: str | None, settings: Settings) -> None:
    if (
        not host
        or host != host.strip()
        or any(c in host for c in (",", "\\", " ", "\t"))
        or host.endswith(":")
    ):
        raise IngressError(400, "invalid_host")
    try:
        parsed = urlsplit("//" + host)
        hostname = parsed.hostname
        port = parsed.port
        if (
            parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Invalid authority.")
        if hostname is None or hostname.lower() not in {
            value.lower().strip("[]") for value in settings.allowed_hosts
        }:
            raise ValueError("Disallowed authority.")
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("Invalid port.")
    except ValueError:
        raise IngressError(400, "invalid_host") from None


def client_ip(scope: Scope, headers: dict[str, str], settings: Settings) -> str:
    peer = scope.get("client")
    try:
        if peer is None or "%" in peer[0]:
            raise ValueError("Invalid peer.")
        address = ipaddress.ip_address(peer[0])
    except ValueError:
        raise IngressError(400, "invalid_peer") from None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    trusted = any(
        address in ipaddress.ip_network(network) for network in settings.trusted_proxy_cidrs
    )
    if "forwarded" in headers:
        raise IngressError(400, "unsupported_forwarding")
    forwarded = headers.get("x-forwarded-for")
    if not trusted:
        return str(address)
    if forwarded is None:
        if "x-forwarded-host" in headers or "x-forwarded-proto" in headers:
            raise IngressError(400, "ambiguous_forwarding")
        return str(address)
    try:
        if forwarded != forwarded.strip() or "%" in forwarded:
            raise ValueError("Invalid forwarding.")
        original = ipaddress.ip_address(forwarded)
    except ValueError:
        raise IngressError(400, "invalid_forwarding") from None
    if headers.get("x-forwarded-proto", "http") not in ("http", "https"):
        raise IngressError(400, "invalid_forwarding")
    if "x-forwarded-host" in headers and headers["x-forwarded-host"] != headers.get("host"):
        raise IngressError(400, "ambiguous_forwarding")
    if isinstance(original, ipaddress.IPv6Address) and original.ipv4_mapped is not None:
        original = original.ipv4_mapped
    return str(original)


async def read_body(receive: Receive, headers: dict[str, str]) -> bytes:
    declared: int | None = None
    if "content-length" in headers:
        value = headers["content-length"]
        if not re.fullmatch(r"[0-9]{1,20}", value):
            raise IngressError(400, "invalid_content_length")
        declared = int(value)
        if declared > HTTP_BODY_MAX_BYTES:
            raise IngressError(413, "body_too_large")
    if "transfer-encoding" in headers and (
        declared is not None or headers["transfer-encoding"].lower() != "chunked"
    ):
        raise IngressError(400, "ambiguous_body")
    if headers.get("content-encoding", "identity").lower() != "identity":
        raise IngressError(415, "unsupported_media_type")
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise IngressError(400, "incomplete_body")
        if message["type"] != "http.request":
            raise IngressError(400, "invalid_body")
        chunk: bytes = message.get("body", b"")
        if len(body) + len(chunk) > HTTP_BODY_MAX_BYTES:
            raise IngressError(413, "body_too_large")
        body.extend(chunk)
        if not message.get("more_body", False):
            break
    if declared is not None and declared != len(body):
        raise IngressError(400, "invalid_content_length")
    if body or "content-type" in headers:
        media = headers.get("content-type", "").lower()
        if not re.fullmatch(r'application/json(?:\s*;\s*charset=(?:utf-8|"utf-8"))?', media):
            raise IngressError(415, "unsupported_media_type")
    return bytes(body)


class SecurityMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        error_handler: Callable[[Request, Exception], Awaitable[Response]],
    ) -> None:
        self.app, self.settings, self.error_handler = app, settings, error_handler

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        state: dict[str, object] = scope.setdefault("state", {})
        state["trace_id"] = uuid4().hex
        services: object = getattr(request.app.state, "services", None)
        headers: dict[str, str] = {}
        context = SpanContext(trace_id=uuid4().hex, span_id=uuid4().hex[:16])
        state["trace_id"] = context.trace_id
        started = False

        async def send_response(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                deferred: object = state.get("deferred_admission")
                if isinstance(deferred, DeferredAdmission) and not deferred.finished:
                    if not isinstance(services, ApiServices):
                        deferred.finished = True
                        raise IngressError(503, "limiter_unavailable")
                    try:
                        decision = await services.run(deferred.fallback)
                    except Exception:
                        deferred.finished = True
                        raise IngressError(503, "limiter_unavailable") from None
                    if not decision.allowed:
                        raise IngressError(429, "rate_limited", retry_after=decision.retry_after)
                started = True
                raw: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                replace = {
                    b"cache-control",
                    b"traceparent",
                    b"access-control-allow-origin",
                    b"access-control-allow-credentials",
                    b"access-control-expose-headers",
                }
                raw = [(name, value) for name, value in raw if name.lower() not in replace]
                raw.append((b"cache-control", b"private, no-store"))
                if context is not None:
                    raw.append((b"traceparent", context.traceparent.encode("ascii")))
                origin = headers.get("origin")
                if origin in self.settings.cors_origins:
                    raw.extend(
                        [
                            (b"access-control-allow-origin", origin.encode("ascii")),
                            (b"access-control-expose-headers", EXPOSE_HEADERS.encode("ascii")),
                        ]
                    )
                vary = [value.decode("latin1") for name, value in raw if name.lower() == b"vary"]
                raw = [(name, value) for name, value in raw if name.lower() != b"vary"]
                raw.append((b"vary", (", ".join(vary + ["Origin"])).encode("latin1")))
                message = {**message, "headers": raw}
            await send(message)

        async def fail(error: Exception) -> None:
            response = await self.error_handler(request, error)
            await response(scope, receive, send_response)

        async def dispatch() -> None:
            if not isinstance(services, ApiServices):
                raise IngressError(503, "service_unavailable")
            ip = client_ip(scope, headers, self.settings)
            state["client_ip"] = ip
            path: str = scope["path"]
            method: str = scope["method"]
            preflight = method == "OPTIONS" and "origin" in headers
            if "origin" in headers:
                allowed = ALLOWED_HEADERS | COMMON_BROWSER_HEADERS
                if preflight:
                    allowed = allowed | {
                        "access-control-request-method",
                        "access-control-request-headers",
                    }
                if any(name not in allowed for name in headers):
                    raise IngressError(403, "cors_denied")
            kind: RequestKind = (
                "auth"
                if method == "POST" and path in AUTH_PATHS
                else "health"
                if method == "GET" and path in ("/health/live", "/health/ready")
                else "chat"
                if method == "POST" and path == "/api/v1/chat"
                else "request"
            )
            principal: Principal | None = None
            state["authentication_checked"] = True
            authorization = headers.get("authorization")
            if kind not in ("auth", "health") and not preflight and authorization is not None:
                parts = authorization.split(" ")
                if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1]:
                    try:
                        principal = await services.run(
                            partial(
                                verify_token,
                                SecretStr(parts[1]),
                                settings=services.settings,
                                sessions=services.sessions,
                            )
                        )
                    except AuthenticationError as error:
                        state["authentication_error"] = error
            state["verified_principal"] = principal
            if method == "POST" and path in ("/mcp", "/webhooks/telegram"):
                state["deferred_admission"] = DeferredAdmission(
                    services.limiter, ip, principal, "mcp" if path == "/mcp" else "telegram"
                )
            else:
                try:
                    decision = await services.run(
                        partial(services.limiter.charge, http_buckets(kind, ip, principal))
                    )
                except Exception:
                    if path != "/health/live":
                        raise IngressError(503, "limiter_unavailable") from None
                else:
                    if not decision.allowed:
                        raise IngressError(429, "rate_limited", retry_after=decision.retry_after)
            if mcp_error is not None:
                raise mcp_error
            body = mcp_body if mcp_body is not None else await read_body(receive, headers)
            if preflight:
                requested = headers.get("access-control-request-method")
                names = headers.get("access-control-request-headers", "")
                requested_headers = (
                    [name.strip().lower() for name in names.split(",")] if names else []
                )
                if requested not in METHODS or any(
                    name not in ALLOWED_HEADERS for name in requested_headers
                ):
                    raise IngressError(403, "cors_denied")
                response = Response(
                    status_code=204,
                    headers={
                        "Access-Control-Allow-Methods": ", ".join(METHODS),
                        "Access-Control-Allow-Headers": ", ".join(sorted(ALLOWED_HEADERS)),
                        "Access-Control-Max-Age": "300",
                    },
                )
                await response(scope, receive, send_response)
                return
            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}

            await self.app(scope, replay, send_response)

        try:
            header_error: Exception | None = None
            mcp_error: Exception | None = None
            mcp_body: bytes | None = None
            try:
                headers = request_headers(scope)
                validate_host(headers.get("host"), self.settings)
                if "origin" in headers and headers["origin"] not in self.settings.cors_origins:
                    raise IngressError(403, "origin_denied")
                if scope["path"] == "/mcp" and scope["method"] == "POST":
                    from unipulse.api.mcp import decode_message

                    try:
                        mcp_body = await read_body(receive, headers)
                        decode_message(mcp_body, state, headers.get("mcp-protocol-version"))
                    except Exception as error:
                        mcp_error = error
            except Exception as error:
                header_error = error
            if isinstance(services, ApiServices):
                metadata_parent = state.get("mcp_traceparent")
                parent = services.telemetry.resolve_parent(
                    headers.get("traceparent"),
                    metadata_parent if isinstance(metadata_parent, str) else None,
                )
                if parent is None:
                    parent = ParentPolicy.ROOT
                async with services.telemetry.astart_span(
                    "http.request", "server", parent=parent, attributes={"component": "api"}
                ) as span:
                    context = span
                    state["trace_id"] = span.trace_id
                    try:
                        if header_error is not None:
                            raise header_error
                        await dispatch()
                    except Exception as error:
                        if started:
                            raise
                        await fail(error)
            else:
                await dispatch()
        except Exception as error:
            if started:
                raise
            await fail(error)
