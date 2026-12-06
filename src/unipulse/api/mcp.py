import base64
import binascii
import json
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Request
from mcp_types import _v2025_11_25 as legacy_schema
from mcp_types import _v2026_07_28 as modern_schema
from mcp_types.methods import (
    validate_client_notification,
    validate_client_request,
    validate_server_result,
)
from pydantic import BaseModel, Field, ValidationError
from starlette.responses import JSONResponse, Response

from unipulse.api.dependencies import CurrentPrincipal, Services
from unipulse.api.rate_limit import McpMethod, ToolName
from unipulse.attendance import calculate_attendance
from unipulse.calendar_export import export_ics
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import AttendanceInput, AttendanceResult, ChatQuestion, Conflict, ScheduleQuery
from unipulse.rag.contracts import Answer, RetrievalError
from unipulse.rag.providers import ProviderError
from unipulse.rag.service import AnswerUnavailable
from unipulse.schedule import detect_conflicts

LEGACY = "2025-11-25"
MODERN = "2026-07-28"
VERSIONS = [MODERN, LEGACY]
PREFIX = "io.modelcontextprotocol/"
TOOLS: tuple[ToolName, ...] = (
    "attendance_calculate",
    "schedule_conflicts",
    "calendar_export",
    "campus_ask",
)
router = APIRouter()


class ConflictsOutput(BaseModel):
    conflicts: list[Conflict]


class CalendarOutput(BaseModel):
    filename: Literal["unipulse.ics"] = "unipulse.ics"
    media_type: Literal["text/calendar; charset=utf-8"] = "text/calendar; charset=utf-8"
    content: Annotated[str, Field(max_length=2 * 1024 * 1024)]


class ToolFailure(BaseModel):
    error: Literal["forbidden", "not_found", "conflict", "service_unavailable"]
    message: Literal["Tool could not be completed."] = "Tool could not be completed."


class RpcFault(Exception):
    def __init__(
        self, code: int, message: str, status: int = 400, *, data: dict[str, object] | None = None
    ) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.data = data
        super().__init__(message)


def object_map(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise RpcFault(-32602, "Invalid params")
    result: dict[str, object] = {}
    for key, item in cast(dict[object, object], value).items():
        if not isinstance(key, str):
            raise RpcFault(-32602, "Invalid params")
        result[key] = item
    return result


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise RpcFault(-32600, "Invalid request")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError("Nonfinite JSON number.")


def decode_message(body: bytes, state: dict[str, object], version: str | None) -> None:
    state["mcp_modern"] = version == MODERN
    try:
        value: object = json.loads(
            body.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant
        )
    except RpcFault:
        raise
    except (ValueError, UnicodeError, RecursionError):
        raise RpcFault(-32700, "Parse error") from None
    if not isinstance(value, dict):
        raise RpcFault(-32600, "Invalid request")
    payload = object_map(value)
    identifier = payload.get("id")
    if type(identifier) in (str, int):
        state["mcp_id"] = identifier
    params = payload.get("params")
    if isinstance(params, dict):
        meta = object_map(params).get("_meta")
        if isinstance(meta, dict):
            metadata = object_map(meta)
            if metadata.get(PREFIX + "protocolVersion") == MODERN:
                state["mcp_modern"] = True
            if "traceparent" in metadata:
                trace = metadata["traceparent"]
                state["mcp_traceparent"] = trace if isinstance(trace, str) else ""
    # Bound recursion independently of Python's parser implementation limit.
    pending: list[tuple[object, int]] = [(payload, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if depth > 32 or nodes > 8192:
            raise RpcFault(-32600, "Invalid request")
        if isinstance(item, dict):
            pending.extend((child, depth + 1) for child in object_map(item).values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in cast(list[object], item))
    state["mcp_payload"] = payload


def rpc_error(
    request: Request, fault: RpcFault, *, headers: dict[str, str] | None = None
) -> JSONResponse:
    error: dict[str, object] = {"code": fault.code, "message": fault.message}
    if fault.data is not None:
        error["data"] = fault.data
    payload: dict[str, object] = {"jsonrpc": "2.0", "error": error}
    identifier: object = getattr(request.state, "mcp_id", None)
    if type(identifier) in (str, int):
        payload["id"] = identifier
    elif not (
        getattr(request.state, "mcp_modern", False) is True
        or request.headers.get("mcp-protocol-version") == MODERN
    ):
        payload["id"] = None
    return JSONResponse(payload, status_code=fault.status, headers=headers)


def _header_name(value: str) -> str:
    if value.startswith("=?base64?") and value.endswith("?="):
        try:
            return base64.b64decode(value[9:-2], validate=True).decode("utf-8")
        except (ValueError, UnicodeError, binascii.Error):
            raise RpcFault(-32020, "Header mismatch") from None
    return value


@dataclass(frozen=True)
class Invocation:
    version: str
    method: McpMethod
    name: ToolName | None
    params: dict[str, object]
    arguments: dict[str, object] | None
    notification: bool


def invocation(request: Request) -> Invocation:
    payload = object_map(getattr(request.state, "mcp_payload", None))
    if (
        payload.keys() - {"jsonrpc", "id", "method", "params"}
        or payload.get("jsonrpc") != "2.0"
        or not isinstance(payload.get("method"), str)
        or ("id" in payload and type(payload["id"]) not in (str, int))
    ):
        raise RpcFault(-32600, "Invalid request")
    method = cast(str, payload["method"])
    params = object_map(payload.get("params", {}))
    meta = object_map(params.get("_meta", {}))
    header = request.headers.get("mcp-protocol-version")
    version = (
        params.get("protocolVersion")
        if method == "initialize"
        else meta.get(PREFIX + "protocolVersion", header)
    )
    if not isinstance(version, str):
        raise RpcFault(-32020, "Header mismatch")
    if version not in VERSIONS:
        raise RpcFault(
            -32022,
            "Unsupported protocol version",
            data={"supported": VERSIONS, "requested": version[:128]},
        )
    modern = version == MODERN
    if (modern or method != "initialize") and header is None:
        raise RpcFault(-32020, "Header mismatch")
    if header is not None and header != version:
        raise RpcFault(-32020, "Header mismatch")
    name = params.get("name") if method == "tools/call" else None
    for key, expected in (("mcp-method", method), ("mcp-name", name)):
        actual = request.headers.get(key)
        if (modern and expected is not None and actual is None) or (
            actual is not None
            and (_header_name(actual) if key == "mcp-name" else actual) != expected
        ):
            raise RpcFault(-32020, "Header mismatch")
    if modern:
        if any(
            key not in meta
            for key in (
                PREFIX + "protocolVersion",
                PREFIX + "clientInfo",
                PREFIX + "clientCapabilities",
            )
        ):
            raise RpcFault(-32602, "Invalid params")
        if not isinstance(meta[PREFIX + "clientInfo"], dict) or not isinstance(
            meta[PREFIX + "clientCapabilities"], dict
        ):
            raise RpcFault(-32602, "Invalid params")
    supported = (
        ("server/discover", "tools/list", "tools/call")
        if modern
        else ("initialize", "notifications/initialized", "tools/list", "tools/call")
    )
    if method not in supported:
        raise RpcFault(-32601, "Method not found", 404)
    notification = "id" not in payload
    if notification != (method == "notifications/initialized"):
        raise RpcFault(-32600, "Invalid request")
    allowed = {"_meta"} | (
        {"protocolVersion", "capabilities", "clientInfo"}
        if method == "initialize"
        else {"name", "arguments"}
        if method == "tools/call"
        else set()
    )
    if params.keys() - allowed:
        raise RpcFault(-32602, "Invalid params")
    try:
        if notification:
            validate_client_notification(method, version, params)
        else:
            validate_client_request(method, version, params)
    except (ValidationError, KeyError, ValueError):
        raise RpcFault(-32602, "Invalid params") from None
    arguments: dict[str, object] | None = None
    if method == "tools/call":
        if name not in TOOLS:
            raise RpcFault(-32602, "Unknown tool")
        arguments = object_map(params.get("arguments", {}))
    return Invocation(
        version,
        cast(McpMethod, method),
        cast(ToolName | None, name),
        params,
        arguments,
        notification,
    )


def validated_arguments(call: Invocation) -> AttendanceInput | ScheduleQuery | ChatQuestion | None:
    if call.arguments is None:
        return None
    try:
        return (
            AttendanceInput.model_validate(call.arguments)
            if call.name == "attendance_calculate"
            else ChatQuestion.model_validate(call.arguments)
            if call.name == "campus_ask"
            else ScheduleQuery.model_validate(call.arguments)
        )
    except (ValidationError, DomainError):
        raise RpcFault(-32602, "Invalid tool arguments") from None


def output_schema(model: type[BaseModel]) -> dict[str, object]:
    success: dict[str, object] = model.model_json_schema(mode="serialization")
    failure: dict[str, object] = ToolFailure.model_json_schema()
    definitions = object_map(success.pop("$defs", {})) | object_map(failure.pop("$defs", {}))
    return {"type": "object", "$defs": definitions, "anyOf": [success, failure]}


def tool_list(role: str) -> list[dict[str, object]]:
    inputs: tuple[type[BaseModel], ...] = (
        AttendanceInput,
        ScheduleQuery,
        ScheduleQuery,
        ChatQuestion,
    )
    outputs: tuple[type[BaseModel], ...] = (
        AttendanceResult,
        ConflictsOutput,
        CalendarOutput,
        Answer,
    )
    return [
        {
            "name": name,
            "description": (
                f"{name}: read-only service in your verified {role} cohort scope; "
                "no identity overrides."
            ),
            "inputSchema": input_schema(input_type),
            "outputSchema": output_schema(output_type),
            "annotations": {
                "readOnlyHint": True,
                "idempotentHint": True,
                "destructiveHint": False,
                "openWorldHint": name == "campus_ask",
            },
        }
        for name, input_type, output_type in zip(TOOLS, inputs, outputs, strict=True)
    ]


def input_schema(model: type[BaseModel]) -> dict[str, object]:
    schema: dict[str, object] = model.model_json_schema()
    if model is AttendanceInput:
        properties = object_map(schema["properties"])
        target = object_map(properties["min_required_pct"])
        defaults: dict[str, object] = AttendanceInput(
            classes_held=0, classes_attended=0
        ).model_dump(mode="json")
        target["default"] = defaults["min_required_pct"]
        properties["min_required_pct"] = target
        schema["properties"] = properties
    return schema


def _result(call: Invocation, result: dict[str, object]) -> dict[str, object]:
    if call.version == MODERN:
        result["resultType"] = "complete"
    try:
        validate_server_result(call.method, call.version, result)
    except (ValidationError, KeyError, ValueError):
        raise RpcFault(-32603, "Internal error", 500) from None
    return result


def mcp_openapi(schema: dict[str, object]) -> None:
    components = object_map(schema["components"])
    schemas = object_map(components["schemas"])
    request_refs: list[dict[str, str]] = []
    result_refs: list[dict[str, str]] = []
    profiles: tuple[tuple[str, tuple[type[BaseModel], ...], tuple[type[BaseModel], ...]], ...] = (
        (
            LEGACY,
            (
                legacy_schema.InitializeRequest,
                legacy_schema.InitializedNotification,
                legacy_schema.ListToolsRequest,
                legacy_schema.CallToolRequest,
            ),
            (
                legacy_schema.InitializeResult,
                legacy_schema.ListToolsResult,
                legacy_schema.CallToolResult,
            ),
        ),
        (
            MODERN,
            (
                modern_schema.DiscoverRequest,
                modern_schema.ListToolsRequest,
                modern_schema.CallToolRequest,
            ),
            (
                modern_schema.DiscoverResult,
                modern_schema.ListToolsResult,
                modern_schema.CallToolResult,
            ),
        ),
    )
    for version, requests, results in profiles:
        prefix = "MCP" + version.replace("-", "_") + "_"
        for models, refs in ((requests, request_refs), (results, result_refs)):
            for model in models:
                definition: dict[str, object] = model.model_json_schema(
                    ref_template="#/components/schemas/" + prefix + "{model}"
                )
                for name, value in object_map(definition.pop("$defs", {})).items():
                    if version == MODERN and name == "RequestMetaObject":
                        metadata = object_map(value)
                        required = cast(list[str], metadata.get("required", []))
                        metadata["required"] = list(
                            dict.fromkeys([*required, PREFIX + "clientInfo"])
                        )
                        value = metadata
                    schemas[prefix + name] = value
                if models is requests:
                    definition["additionalProperties"] = False
                name = prefix + model.__name__
                schemas[name] = definition
                refs.append({"$ref": "#/components/schemas/" + name})
    components["schemas"] = schemas
    schema["components"] = components
    error_schema: dict[str, object] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["jsonrpc", "error"],
        "properties": {
            "jsonrpc": {"const": "2.0"},
            "id": {"type": ["string", "integer", "null"]},
            "error": {
                "type": "object",
                "required": ["code", "message"],
                "properties": {
                    "code": {"type": "integer"},
                    "message": {"type": "string"},
                    "data": {"type": "object"},
                },
            },
        },
    }
    success_schema: dict[str, object] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["jsonrpc", "id", "result"],
        "properties": {
            "jsonrpc": {"const": "2.0"},
            "id": {"type": ["string", "integer"]},
            "result": {"anyOf": result_refs},
        },
    }
    paths = object_map(schema["paths"])
    item = object_map(paths["/mcp"])
    operation = object_map(item["post"])
    operation["description"] = (
        "Bearer-authenticated MCP profiles 2025-11-25 and 2026-07-28. "
        "Modern requests require namespaced per-request metadata and matching routing headers. "
        "Only complete results; no sessions, GET streams or OAuth discovery. "
        "Schemas are generated from pinned mcp-types 2.3.0."
    )
    operation["requestBody"] = {
        "required": True,
        "content": {"application/json": {"schema": {"anyOf": request_refs}}},
    }
    operation["parameters"] = [
        {
            "name": "MCP-Protocol-Version",
            "in": "header",
            "required": False,
            "description": "Required except for legacy initialize; must match body profile.",
            "schema": {"type": "string", "enum": VERSIONS},
        },
        {
            "name": "Mcp-Method",
            "in": "header",
            "required": False,
            "description": "Required for modern requests; when supplied must match body method.",
            "schema": {"type": "string"},
        },
        {
            "name": "Mcp-Name",
            "in": "header",
            "required": False,
            "description": (
                "Required for modern tools/call; UTF-8 Base64 sentinel allowed; "
                "must match body name."
            ),
            "schema": {"type": "string"},
        },
    ]
    responses = object_map(operation["responses"])
    for status in (200, 400, 401, 403, 404, 405, 413, 415, 429, 500, 503):
        response = object_map(responses.get(str(status), {}))
        response["description"] = "MCP JSON-RPC result" if status == 200 else "MCP JSON-RPC error"
        response["content"] = {
            "application/json": {"schema": success_schema if status == 200 else error_schema}
        }
        response_headers = object_map(response.get("headers", {}))
        response_headers.update(
            {
                "Cache-Control": {"schema": {"type": "string", "const": "private, no-store"}},
                "traceparent": {
                    "schema": {"type": "string", "pattern": "^00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]$"}
                },
            }
        )
        if status == 401:
            response_headers["WWW-Authenticate"] = {"schema": {"type": "string", "const": "Bearer"}}
        if status == 429:
            response_headers["Retry-After"] = {"schema": {"type": "integer", "minimum": 1}}
        response["headers"] = response_headers
        responses[str(status)] = response
    operation["responses"] = responses
    item["post"] = operation
    paths["/mcp"] = item
    schema["paths"] = paths


@router.post(
    "/mcp",
    response_class=Response,
    responses={
        200: {"description": "Versioned MCP JSON-RPC response"},
        202: {"description": "Accepted notification; empty body"},
    },
)
async def endpoint(request: Request, principal: CurrentPrincipal, services: Services) -> Response:
    call = invocation(request)
    await services.admit_mcp(request, method=call.method, name=call.name)
    arguments = validated_arguments(call)
    if call.notification:
        return Response(status_code=202)
    if call.method == "initialize":
        result: dict[str, object] = {
            "protocolVersion": LEGACY,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "UniPulse", "version": "0.1.0"},
        }
    elif call.method == "server/discover":
        result = {
            "supportedVersions": VERSIONS,
            "capabilities": {"tools": {}},
            "_meta": {PREFIX + "serverInfo": {"name": "UniPulse", "version": "0.1.0"}},
            "ttlMs": 300000,
            "cacheScope": "private",
        }
    elif call.method == "tools/list":
        result = {"tools": tool_list(principal.role)}
        if call.version == MODERN:
            result.update(ttlMs=300000, cacheScope="private")
    else:
        try:
            output: BaseModel
            if call.name == "attendance_calculate" and isinstance(arguments, AttendanceInput):
                output = await services.run(partial(calculate_attendance, arguments))
            elif call.name == "campus_ask" and isinstance(arguments, ChatQuestion):
                output = await services.answers.answer_question(arguments.question, principal)
            elif isinstance(arguments, ScheduleQuery):
                query = arguments
                if call.name == "schedule_conflicts":
                    output = await services.run(
                        lambda: ConflictsOutput(
                            conflicts=detect_conflicts(services.occurrences(principal, query))
                        )
                    )
                else:
                    output = await services.run(
                        lambda: CalendarOutput(
                            content=export_ics(
                                services.occurrences(principal, query),
                                services.database.clock(),
                            ).decode("utf-8")
                        )
                    )
            else:
                raise RpcFault(-32603, "Internal error", 500)
            failed = False
        except ValidationError:
            raise RpcFault(-32603, "Internal error", 500) from None
        except DomainError as error:
            error_code: Literal["forbidden", "not_found", "conflict", "service_unavailable"] = (
                "forbidden"
                if error.code == ErrorCode.FORBIDDEN
                else "not_found"
                if error.code == ErrorCode.NOT_FOUND
                else "conflict"
                if error.code == ErrorCode.CONFLICT
                else "service_unavailable"
            )
            output = ToolFailure(error=error_code)
            failed = True
        except (AnswerUnavailable, RetrievalError, ProviderError):
            output = ToolFailure(error="service_unavailable")
            failed = True
        structured: dict[str, object] = output.model_dump(mode="json")
        result = {
            "content": [{"type": "text", "text": json.dumps(structured, ensure_ascii=False)}],
            "structuredContent": structured,
            "isError": failed,
        }
    envelope: dict[str, object] = {
        "jsonrpc": "2.0",
        "id": request.state.mcp_id,
        "result": _result(call, result),
    }
    return JSONResponse(envelope)
