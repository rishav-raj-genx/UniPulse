import asyncio
import importlib
import importlib.metadata
import importlib.util
import inspect
import logging
import math
import re
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum, StrEnum
from functools import wraps
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Annotated, Literal, ParamSpec, Protocol, TypeVar, cast, runtime_checkable

from pydantic import ConfigDict, Field, model_validator

from unipulse.config import Settings
from unipulse.db import Database
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    BridgeCorrelation,
    SpanAttributes,
    SpanKind,
    SpanRecord,
    StrictInteger,
    StrictModel,
)
from unipulse.repositories import SpanCleanupResult, SpanRepository

P = ParamSpec("P")
R = TypeVar("R")
_LOGGER = logging.getLogger(__name__)


class DiagnosticCode(StrEnum):
    BRIDGE_UNAVAILABLE = "bridge_unavailable"
    BRIDGE_FAILED = "bridge_failed"
    STORAGE_FAILED = "storage_failed"
    INVALID_CONTEXT = "invalid_context"
    INVALID_METADATA = "invalid_metadata"
    INVALID_USAGE = "invalid_usage"
    CLOCK_FAILED = "clock_failed"


class ParentPolicy(Enum):
    ROOT = "root"


class TraceContextConflict(DomainError):
    status_code = 400

    def __init__(self) -> None:
        super().__init__(ErrorCode.VALIDATION)


class SpanContext(StrictModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)
    trace_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    span_id: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
    trace_flags: Annotated[StrictInteger, Field(ge=0, le=255)] = 0

    @model_validator(mode="after")
    def nonzero_ids(self) -> "SpanContext":
        if int(self.trace_id, 16) == 0 or int(self.span_id, 16) == 0:
            raise ValueError("Nonzero trace identifiers required.")
        return self

    @property
    def traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.span_id}-{self.trace_flags & 1:02x}"


def parse_traceparent(value: object) -> SpanContext | None:
    if type(value) is not str or not 55 <= len(value) <= 512 or not value.isascii():
        return None
    match = re.fullmatch(r"([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})", value[:55])
    if match is None or match[1] == "ff":
        return None
    if match[1] == "00" and len(value) != 55:
        return None
    if len(value) > 55 and (
        value[55] != "-" or any(not 33 <= ord(character) <= 126 for character in value)
    ):
        return None
    try:
        return SpanContext(trace_id=match[2], span_id=match[3], trace_flags=int(match[4], 16))
    except ValueError:
        return None


@runtime_checkable
class SpanBridge(Protocol):
    def export_span(self, *, span: SpanRecord) -> object: ...


class SpanWriter(Protocol):
    def insert(self, span: SpanRecord) -> None: ...
    def purge_expired(self, *, now: datetime, limit: int = 100) -> SpanCleanupResult: ...


@runtime_checkable
class _BridgeFactory(Protocol):
    def __call__(self) -> object: ...


def _checked_bridge(value: object) -> SpanBridge:
    if not isinstance(value, SpanBridge) or inspect.iscoroutinefunction(value.export_span):
        raise ValueError("Incompatible adapter.")
    signature = inspect.signature(value.export_span)
    if set(signature.parameters) != {"span"} or signature.parameters["span"].kind not in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    ):
        raise ValueError("Incompatible adapter.")
    signature.bind(span=object())
    return value


def discover_bridge(configured_path: Path) -> SpanBridge:
    distribution = importlib.metadata.distribution("traceguard")
    entries = [entry for entry in distribution.entry_points if entry.group == "unipulse.telemetry"]
    if len(entries) != 1:
        raise ValueError("No declared adapter.")
    entry = entries[0]
    if not re.fullmatch(
        r"traceguard(?:\.[a-zA-Z][a-zA-Z0-9_]*)*:[a-zA-Z][a-zA-Z0-9_]*", entry.value
    ):
        raise ValueError("Invalid adapter declaration.")
    roots = (
        Path(str(distribution.locate_file("traceguard"))).resolve(),
        (configured_path / "src" / "traceguard").resolve(),
        (configured_path / "traceguard").resolve(),
    )
    package = importlib.util.find_spec("traceguard")
    if package is None or package.origin is None:
        raise ImportError("Package unavailable.")
    if not any(Path(package.origin).resolve().is_relative_to(root) for root in roots):
        raise ImportError("Untrusted package location.")
    module_name, attribute = entry.value.split(":")
    adapter = importlib.util.find_spec(module_name)
    if (
        adapter is None
        or adapter.origin is None
        or not any(Path(adapter.origin).resolve().is_relative_to(root) for root in roots)
    ):
        raise ImportError("Untrusted adapter location.")
    module = importlib.import_module(module_name)
    if module.__file__ is None or not any(
        Path(module.__file__).resolve().is_relative_to(root) for root in roots
    ):
        raise ImportError("Untrusted adapter location.")
    factory: object = getattr(module, attribute)
    if not isinstance(factory, _BridgeFactory) or inspect.iscoroutinefunction(factory):
        raise ValueError("Incompatible factory.")
    if inspect.signature(factory).parameters:
        raise ValueError("Incompatible factory.")
    return _checked_bridge(factory())


@dataclass
class _SpanState:
    context: SpanContext
    parent_span_id: str | None
    name: str
    kind: SpanKind
    started_at: datetime
    ticks: float | None
    attributes: SpanAttributes = field(default_factory=dict)


class _TraceDecorator:
    def __init__(self, telemetry: "Telemetry", name: str, kind: SpanKind) -> None:
        self.telemetry = telemetry
        self.name = name
        self.kind = kind

    def __call__(self, function: Callable[P, R]) -> Callable[P, R]:
        if inspect.iscoroutinefunction(function):
            asynchronous = cast(Callable[P, Awaitable[object]], function)

            @wraps(function)
            async def async_wrapper(*args: P.args, **kwargs: P.kwargs) -> object:
                async with self.telemetry.astart_span(self.name, self.kind):
                    return await asynchronous(*args, **kwargs)

            return cast(Callable[P, R], async_wrapper)

        @wraps(function)
        def sync_wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            with self.telemetry.start_span(self.name, self.kind):
                return function(*args, **kwargs)

        return sync_wrapper


class Telemetry:
    def __init__(
        self,
        database: Database,
        *,
        backend: Literal["auto", "local", "traceguard"] = "auto",
        traceguard_path: Path | None = None,
        bridge: object = None,
        writer: SpanWriter | None = None,
        diagnostic: Callable[[DiagnosticCode], None] | None = None,
    ) -> None:
        self.database = database
        self._writer = (
            writer if writer is not None else SpanRepository(database, context="local-telemetry")
        )
        self._path = (
            traceguard_path if traceguard_path is not None else Path("../traceguard").resolve()
        )
        self._injected_bridge = bridge
        self._bridge: SpanBridge | None = None
        self._bridge_checked = backend == "local"
        self._io_slots = BoundedSemaphore(4)
        self._bridge_lock = Lock()
        self._diagnostic_lock = Lock()
        self._reported: dict[DiagnosticCode, None] = {}
        self._diagnostic = diagnostic
        self._active: ContextVar[_SpanState | None] = ContextVar("unipulse_span", default=None)

    @classmethod
    def from_settings(cls, settings: Settings, database: Database) -> "Telemetry":
        return cls(
            database, backend=settings.telemetry_backend, traceguard_path=settings.traceguard_path
        )

    @property
    def current(self) -> SpanContext | None:
        state = self._active.get()
        return state.context if state is not None else None

    @property
    def traceparent(self) -> str | None:
        context = self.current
        return context.traceparent if context is not None else None

    @property
    def bridge_available(self) -> bool:
        return self._bridge is not None

    @property
    def diagnostics(self) -> tuple[DiagnosticCode, ...]:
        with self._diagnostic_lock:
            return tuple(self._reported)

    def _emit(self, code: DiagnosticCode) -> None:
        with self._diagnostic_lock:
            if code in self._reported:
                return
            self._reported[code] = None
        try:
            if self._diagnostic is None:
                _LOGGER.warning("UniPulse telemetry: %s", code.value)
            else:
                self._diagnostic(code)
        except Exception:
            pass

    def _get_bridge(self) -> SpanBridge | None:
        if self._bridge_checked:
            return self._bridge
        with self._bridge_lock:
            if self._bridge_checked:
                return self._bridge
            try:
                self._bridge = (
                    _checked_bridge(self._injected_bridge)
                    if self._injected_bridge is not None
                    else discover_bridge(self._path)
                )
            except Exception:
                self._bridge_checked = True
                self._emit(DiagnosticCode.BRIDGE_UNAVAILABLE)
            else:
                self._bridge_checked = True
        return self._bridge

    def _now(self) -> datetime:
        try:
            value = self.database.clock()
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("Aware clock required.")
            return value.astimezone(UTC)
        except Exception:
            self._emit(DiagnosticCode.CLOCK_FAILED)
            return datetime.now(UTC)

    def _ticks(self) -> float | None:
        try:
            value = time.perf_counter()
            if not math.isfinite(value):
                raise ValueError("Invalid clock.")
            return value
        except Exception:
            self._emit(DiagnosticCode.CLOCK_FAILED)
            return None

    def resolve_parent(
        self,
        http_traceparent: str | None = None,
        mcp_traceparent: str | None = None,
    ) -> SpanContext | ParentPolicy | None:
        values = [value for value in (http_traceparent, mcp_traceparent) if value is not None]
        parents = [parse_traceparent(value) for value in values]
        if (
            len(parents) == 2
            and parents[0] is not None
            and parents[1] is not None
            and values[0] != values[1]
        ):
            raise TraceContextConflict()
        if any(parent is None for parent in parents):
            self._emit(DiagnosticCode.INVALID_CONTEXT)
            return ParentPolicy.ROOT
        return parents[0] if parents else None

    def _metadata(self, values: Mapping[str, object] | None) -> SpanAttributes:
        result: SpanAttributes = {}
        if values is None:
            return result
        try:
            for index, (key, value) in enumerate(values.items()):
                if index >= 16:
                    self._emit(DiagnosticCode.INVALID_METADATA)
                    break
                if type(key) is not str:
                    self._emit(DiagnosticCode.INVALID_METADATA)
                    continue
                if key == "count" and type(value) is int and 0 <= value <= 9223372036854775807:
                    result["count"] = value
                elif (
                    key == "safe_hash"
                    and type(value) is str
                    and re.fullmatch(r"[0-9a-f]{64}", value)
                ):
                    result["safe_hash"] = value
                elif (
                    key == "component"
                    and type(value) is str
                    and value
                    in (
                        "auth",
                        "storage",
                        "rag",
                        "api",
                        "mcp",
                        "telegram",
                        "telemetry",
                        "test",
                    )
                ):
                    result["component"] = value
                elif (
                    key == "outcome"
                    and type(value) is str
                    and value
                    in (
                        "ok",
                        "error",
                        "cancelled",
                        "degraded",
                        "abstained",
                    )
                ):
                    result["outcome"] = value
                else:
                    self._emit(DiagnosticCode.INVALID_METADATA)
        except Exception:
            self._emit(DiagnosticCode.INVALID_METADATA)
        return result

    def _prepare_span(
        self,
        name: str,
        kind: SpanKind = "internal",
        parent: SpanContext | str | ParentPolicy | None = None,
        *,
        attributes: Mapping[str, object] | None = None,
    ) -> _SpanState:
        selected: SpanContext | None = None
        if parent is None:
            selected = self.current
        elif isinstance(parent, str):
            selected = parse_traceparent(parent)
            if selected is None:
                self._emit(DiagnosticCode.INVALID_CONTEXT)
        elif isinstance(parent, SpanContext):
            try:
                selected = SpanContext.model_validate(parent.model_dump())
            except Exception:
                self._emit(DiagnosticCode.INVALID_CONTEXT)
        elif parent is not ParentPolicy.ROOT:
            self._emit(DiagnosticCode.INVALID_CONTEXT)
        if type(name) is not str or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", name):
            name = "unipulse.span"
            self._emit(DiagnosticCode.INVALID_METADATA)
        if kind not in ("internal", "server", "client"):
            kind = "internal"
            self._emit(DiagnosticCode.INVALID_METADATA)
        context = SpanContext(
            trace_id=selected.trace_id if selected is not None else _new_id(16),
            span_id=_new_id(8, exclude=selected.span_id if selected else None),
            trace_flags=(selected.trace_flags & 1) if selected is not None else 0,
        )
        state = _SpanState(
            context=context,
            parent_span_id=selected.span_id if selected else None,
            name=name,
            kind=kind,
            started_at=self._now(),
            ticks=self._ticks(),
            attributes=self._metadata(attributes),
        )
        return state

    @contextmanager
    def start_span(
        self,
        name: str,
        kind: SpanKind = "internal",
        parent: SpanContext | str | ParentPolicy | None = None,
        *,
        attributes: Mapping[str, object] | None = None,
    ) -> Iterator[SpanContext]:
        state = self._prepare_span(name, kind, parent, attributes=attributes)
        token = self._active.set(state)
        completed = False
        try:
            yield state.context
            completed = True
        finally:
            self._active.reset(token)
            self._finish(state, completed)

    @asynccontextmanager
    async def astart_span(
        self,
        name: str,
        kind: SpanKind = "internal",
        parent: SpanContext | str | ParentPolicy | None = None,
        *,
        attributes: Mapping[str, object] | None = None,
    ) -> AsyncIterator[SpanContext]:
        state = self._prepare_span(name, kind, parent, attributes=attributes)
        token = self._active.set(state)
        completed = False
        try:
            yield state.context
            completed = True
        finally:
            self._active.reset(token)
            await asyncio.to_thread(self._finish, state, completed)

    def trace_call(self, name: str, kind: SpanKind = "internal") -> _TraceDecorator:
        return _TraceDecorator(self, name, kind)

    def record_usage(self, *, input_tokens: int = 0, output_tokens: int = 0) -> None:
        state = self._active.get()
        if state is None:
            self._emit(DiagnosticCode.INVALID_USAGE)
            return
        counts: dict[Literal["input_tokens", "output_tokens"], int] = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
        updated: dict[Literal["input_tokens", "output_tokens"], int] = {}
        for key, value in counts.items():
            prior = state.attributes.get(key, 0)
            if (
                type(value) is not int
                or value < 0
                or type(prior) is not int
                or prior + value > 9223372036854775807
            ):
                self._emit(DiagnosticCode.INVALID_USAGE)
                return
            updated[key] = prior + value
        state.attributes["input_tokens"] = updated["input_tokens"]
        state.attributes["output_tokens"] = updated["output_tokens"]

    def _finish(self, state: _SpanState, completed: bool) -> None:
        with self._io_slots:
            self._finish_unlocked(state, completed)

    def _finish_unlocked(self, state: _SpanState, completed: bool) -> None:
        try:
            ticks = self._ticks()
            duration = 0.0 if ticks is None or state.ticks is None else (ticks - state.ticks) * 1000
            if ticks is None or state.ticks is None:
                state.attributes["outcome"] = "degraded"
            span = SpanRecord(
                trace_id=state.context.trace_id,
                span_id=state.context.span_id,
                parent_span_id=state.parent_span_id,
                name=state.name,
                kind=state.kind,
                started_at=state.started_at,
                ended_at=max(state.started_at, self._now()),
                duration_ms=max(0.0, duration),
                status="ok" if completed else "error",
                attributes=state.attributes | {"trace_flags": f"{state.context.trace_flags:02x}"},
            )
            bridge = self._get_bridge()
            if bridge is not None:
                try:
                    result = bridge.export_span(span=SpanRecord.model_validate(span.model_dump()))
                    if result is not None:
                        correlation = BridgeCorrelation.model_validate(
                            result.model_dump() if isinstance(result, BridgeCorrelation) else result
                        )
                        span.attributes["bridge_trace_id"] = correlation.trace_id
                        span.attributes["bridge_span_id"] = correlation.span_id
                except Exception:
                    self._bridge = None
                    self._emit(DiagnosticCode.BRIDGE_FAILED)
            self._writer.insert(span)
            self._writer.purge_expired(now=self._now())
        except Exception:
            self._emit(DiagnosticCode.STORAGE_FAILED)


def _new_id(size: int, *, exclude: str | None = None) -> str:
    value = secrets.token_hex(size)
    while int(value, 16) == 0 or value == exclude:
        value = secrets.token_hex(size)
    return value
