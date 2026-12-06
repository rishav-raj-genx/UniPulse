import asyncio
import hashlib
import inspect
import json
import logging
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import assert_type

import pytest
from pydantic import ValidationError

from unipulse.db import Database
from unipulse.models import BridgeCorrelation, SpanRecord
from unipulse.repositories import SpanCleanupResult, SpanRepository
from unipulse.telemetry import (
    DiagnosticCode,
    ParentPolicy,
    SpanContext,
    Telemetry,
    TraceContextConflict,
    parse_traceparent,
)

PARENT = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"
CANARY = "CANARY-secret-password-token-payload-do-not-log"


class CompatibleBridge:
    def __init__(self) -> None:
        self.records: list[SpanRecord] = []

    def export_span(self, *, span: SpanRecord) -> object:
        self.records.append(span)
        return BridgeCorrelation(
            trace_id="12345678-1234-4234-8234-123456789abc", span_id="123456789"
        )


class FailingWriter:
    def insert(self, span: SpanRecord) -> None:
        raise RuntimeError(CANARY)

    def purge_expired(self, *, now: datetime, limit: int = 100) -> SpanCleanupResult:
        raise RuntimeError(CANARY)


def read(database: Database, context: SpanContext) -> list[SpanRecord]:
    return SpanRepository(database, context="local-telemetry").trace(context.trace_id)


def test_local_parent_children_and_cleanup(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("parent", "server", PARENT) as parent:
        assert telemetry.traceparent == parent.traceparent
        assert parent.trace_id == "a" * 32 and parent.span_id != "b" * 16
        with telemetry.start_span("child", "client") as child:
            assert child.trace_id == parent.trace_id and child.span_id != parent.span_id
            telemetry.record_usage(input_tokens=3, output_tokens=4)
            telemetry.record_usage(input_tokens=2)
            assert telemetry.traceparent == child.traceparent
        assert telemetry.current == parent
    assert telemetry.current is None and telemetry.traceparent is None
    records = {record.name: record for record in read(database, parent)}
    assert records["parent"].parent_span_id == "b" * 16
    assert records["child"].parent_span_id == parent.span_id
    assert records["child"].attributes["input_tokens"] == 5
    assert records["child"].attributes["output_tokens"] == 4
    assert all(
        record.status == "ok" and record.attributes["trace_flags"] == "01"
        for record in records.values()
    )
    assert telemetry.diagnostics == ()


@pytest.mark.parametrize(
    "value",
    [
        "",
        "invalid",
        PARENT.upper(),
        "ff" + PARENT[2:],
        PARENT + "-extra",
        "00-" + "0" * 32 + "-" + "b" * 16 + "-01",
        "00-" + "a" * 32 + "-" + "0" * 16 + "-01",
        PARENT[:-2] + "gg",
        PARENT[:-2] + "1",
        PARENT + "\n",
        None,
        42,
        "01" + PARENT[2:] + "-\x00",
    ],
)
def test_invalid_context_never_propagates(database: Database, value: object) -> None:
    assert parse_traceparent(value) is None
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("outer", parent=PARENT) as outer:
        parent_value = value if isinstance(value, str) else ""
        with telemetry.start_span("fresh", parent=parent_value) as fresh:
            assert fresh.trace_id != outer.trace_id
    assert read(database, fresh)[0].parent_span_id is None
    assert telemetry.diagnostics == (DiagnosticCode.INVALID_CONTEXT,)


@pytest.mark.parametrize("flags,expected", [("00", "00"), ("01", "01"), ("02", "00"), ("ff", "01")])
def test_flags_mask_reserved_bits(database: Database, flags: str, expected: str) -> None:
    parent = parse_traceparent(PARENT[:-2] + flags)
    assert parent is not None
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("flags", parent=parent) as context:
        assert context.traceparent.endswith("-" + expected)
    assert read(database, context)[0].attributes["trace_flags"] == expected


def test_future_version_known_fields_only(database: Database) -> None:
    context = parse_traceparent("01" + PARENT[2:] + "-opaque-fields")
    assert context is not None and context.traceparent == PARENT
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("future", parent=context) as child:
        assert child.traceparent.startswith("00-")
        assert child.trace_id == context.trace_id


def test_header_meta_matching_conflict_and_forced_root(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    assert telemetry.resolve_parent(PARENT, PARENT) == parse_traceparent(PARENT)
    with pytest.raises(TraceContextConflict) as caught:
        telemetry.resolve_parent(PARENT, PARENT.replace("a" * 32, "c" * 32))
    assert caught.value.status_code == 400
    assert telemetry.current is None
    with telemetry.start_span("active", parent=PARENT) as active:
        invalid = telemetry.resolve_parent(PARENT, CANARY)
        assert invalid is ParentPolicy.ROOT
        with telemetry.start_span("fresh", parent=invalid) as fresh:
            assert fresh.trace_id != active.trace_id
    assert read(database, fresh)[0].parent_span_id is None


def test_separate_roots_and_instances(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("one") as one:
        other = Telemetry(database, backend="local")
        assert other.current is None
        with other.start_span("other") as separate:
            assert separate.trace_id != one.trace_id
    with telemetry.start_span("two") as two:
        assert two.trace_id != one.trace_id
    assert telemetry.current is None


@pytest.mark.asyncio
async def test_nested_async_concurrency(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    ready = asyncio.Event()
    seen: list[SpanContext] = []

    async def child() -> SpanContext:
        async with telemetry.astart_span("child") as context:
            seen.append(context)
            if len(seen) == 2:
                ready.set()
            await ready.wait()
            assert telemetry.current == context
            telemetry.record_usage(input_tokens=1)
            async with telemetry.astart_span("grandchild") as nested:
                await asyncio.sleep(0)
                assert telemetry.current == nested
                assert nested.trace_id == context.trace_id
            assert telemetry.current == context
        return context

    async with telemetry.astart_span("root") as root:
        first, second = await asyncio.gather(child(), child())
        assert first.span_id != second.span_id
        assert telemetry.current == root
    records = read(database, root)
    assert len(records) == 5
    children = [record for record in records if record.name == "child"]
    assert all(record.parent_span_id == root.span_id for record in children)
    assert all(record.attributes["input_tokens"] == 1 for record in children)
    assert (
        "input_tokens" not in next(record for record in records if record.name == "root").attributes
    )
    assert telemetry.current is None


@pytest.mark.asyncio
async def test_concurrent_roots_do_not_leak(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")

    async def work() -> SpanContext:
        async with telemetry.astart_span("root", parent=ParentPolicy.ROOT) as root:
            await asyncio.sleep(0)
            assert telemetry.current == root
            return root

    one, two = await asyncio.gather(work(), work())
    assert one.trace_id != two.trace_id
    assert read(database, one)[0].parent_span_id is None
    assert read(database, two)[0].parent_span_id is None
    assert telemetry.current is None


def test_decorators_preserve_sync_types_and_signature(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")

    @telemetry.trace_call("sync.operation")
    def work(value: int, *, suffix: str = "ok") -> str:
        assert telemetry.current is not None
        return str(value) + suffix

    assert assert_type(work(3), str) == "3ok"
    assert str(inspect.signature(work)) == "(value: int, *, suffix: str = 'ok') -> str"
    assert work.__name__ == "work"
    assert not inspect.iscoroutinefunction(work)
    assert telemetry.current is None


@pytest.mark.asyncio
async def test_decorators_preserve_async_types_and_signature(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")

    @telemetry.trace_call("async.operation")
    async def work(value: int) -> int:
        assert telemetry.current is not None
        await asyncio.sleep(0)
        return value + 1

    assert assert_type(await work(3), int) == 4
    assert inspect.iscoroutinefunction(work)
    assert str(inspect.signature(work)) == "(value: int) -> int"
    assert telemetry.current is None


def test_exception_identity_and_writer_logger_failures(database: Database) -> None:
    def fail_diagnostic(code: DiagnosticCode) -> None:
        raise RuntimeError(CANARY)

    telemetry = Telemetry(
        database, backend="local", writer=FailingWriter(), diagnostic=fail_diagnostic
    )
    error = ValueError(CANARY)
    with pytest.raises(ValueError) as caught:
        with telemetry.start_span("failure"):
            raise error
    assert caught.value is error
    with telemetry.start_span("success"):
        result = 42
    assert result == 42 and telemetry.current is None
    assert telemetry.diagnostics == (DiagnosticCode.STORAGE_FAILED,)


@pytest.mark.asyncio
async def test_cancellation_propagates_and_is_recorded(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    started = asyncio.Event()
    contexts: list[SpanContext] = []

    async def work() -> None:
        async with telemetry.astart_span("cancel") as context:
            contexts.append(context)
            started.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(work())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert telemetry.current is None
    assert read(database, contexts[0])[0].status == "error"


@pytest.mark.parametrize("exception", [KeyboardInterrupt, SystemExit])
def test_business_baseexception_propagates(
    database: Database, exception: type[BaseException]
) -> None:
    telemetry = Telemetry(database, backend="local")
    original = exception()
    with pytest.raises(exception) as caught:
        with telemetry.start_span("interrupt") as context:
            raise original
    assert caught.value is original and telemetry.current is None
    assert read(database, context)[0].status == "error"


def test_closed_database_is_nonfatal(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    import sqlite3
    from collections.abc import Iterator
    from contextlib import contextmanager

    connection = sqlite3.connect(database.path)
    connection.close()

    @contextmanager
    def closed() -> Iterator[sqlite3.Connection]:
        yield connection

    monkeypatch.setattr(database, "connect", closed)
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("closed"):
        result = "preserved"
    assert result == "preserved"
    assert telemetry.diagnostics == (DiagnosticCode.STORAGE_FAILED,)
    assert telemetry.current is None


def test_bridge_double_mapping_and_w3c_authority(database: Database) -> None:
    bridge = CompatibleBridge()
    telemetry = Telemetry(database, bridge=bridge)
    assert not telemetry.bridge_available
    with telemetry.start_span("bridged", parent=PARENT) as context:
        pass
    stored = read(database, context)[0]
    assert telemetry.bridge_available and len(bridge.records) == 1
    assert stored.trace_id == context.trace_id and stored.span_id == context.span_id
    assert bridge.records[0].trace_id == context.trace_id
    assert stored.attributes["bridge_trace_id"] == "12345678-1234-4234-8234-123456789abc"
    assert stored.attributes["bridge_span_id"] == "123456789"


def test_bridge_cannot_mutate_local_ids(database: Database) -> None:
    class MutatingBridge:
        def export_span(self, *, span: SpanRecord) -> object:
            span.trace_id = "f" * 32
            return None

    telemetry = Telemetry(database, bridge=MutatingBridge())
    with telemetry.start_span("immutable") as context:
        pass
    assert read(database, context)[0].trace_id == context.trace_id


def test_failed_bridge_degrades_once(database: Database, caplog: pytest.LogCaptureFixture) -> None:
    class BrokenBridge:
        def __init__(self) -> None:
            self.calls = 0

        def export_span(self, *, span: SpanRecord) -> object:
            self.calls += 1
            raise RuntimeError(CANARY)

    bridge = BrokenBridge()
    telemetry = Telemetry(database, bridge=bridge)
    with caplog.at_level(logging.WARNING):
        with telemetry.start_span("one") as one:
            pass
        with telemetry.start_span("two") as two:
            pass
    assert bridge.calls == 1 and not telemetry.bridge_available
    assert len(read(database, one)) == len(read(database, two)) == 1
    assert telemetry.diagnostics == (DiagnosticCode.BRIDGE_FAILED,)
    assert caplog.text.count("bridge_failed") == 1 and CANARY not in caplog.text


def test_wrong_signature_is_never_called(database: Database) -> None:
    class WrongBridge:
        def export_span(self, wrong_argument: str) -> object:
            pytest.fail("Incompatible adapter must never run")

    telemetry = Telemetry(database, bridge=WrongBridge())
    with telemetry.start_span("wrong") as context:
        pass
    assert len(read(database, context)) == 1
    assert telemetry.diagnostics == (DiagnosticCode.BRIDGE_UNAVAILABLE,)


def test_baseexception_from_export_is_not_swallowed(database: Database) -> None:
    class InterruptingBridge:
        def export_span(self, *, span: SpanRecord) -> object:
            raise KeyboardInterrupt()

    telemetry = Telemetry(database, bridge=InterruptingBridge())
    with pytest.raises(KeyboardInterrupt):
        with telemetry.start_span("interrupt"):
            pass
    assert telemetry.current is None


def test_secret_canaries_and_attribute_bounds(
    database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    telemetry = Telemetry(database, backend="local")
    digest = hashlib.sha256(CANARY.encode()).hexdigest()
    with caplog.at_level(logging.WARNING):
        with telemetry.start_span(
            "safe.operation",
            attributes={
                "prompt": CANARY,
                "token": CANARY,
                "passcode": CANARY,
                "pdf": CANARY,
                "component": CANARY,
                "outcome": CANARY,
                "count": True,
                "safe_hash": digest,
            },
        ) as context:
            telemetry.record_usage(input_tokens=-1)
    text = "\n".join(record.model_dump_json() for record in read(database, context)) + caplog.text
    assert CANARY not in text
    assert read(database, context)[0].attributes == {"safe_hash": digest, "trace_flags": "00"}
    assert telemetry.diagnostics == (DiagnosticCode.INVALID_METADATA, DiagnosticCode.INVALID_USAGE)


def test_decorator_does_not_capture_args_return_or_exception(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    contexts: list[SpanContext] = []

    @telemetry.trace_call("safe.call")
    def echo(value: str) -> str:
        context = telemetry.current
        assert context is not None
        contexts.append(context)
        return value

    assert echo(CANARY) == CANARY
    assert CANARY not in read(database, contexts[0])[0].model_dump_json()


def test_retention_is_bounded_and_detaches_foreign_links(database: Database, now: datetime) -> None:
    telemetry = Telemetry(database, backend="local")
    repository = SpanRepository(database, context="local-telemetry")
    database.clock = lambda: now - timedelta(days=8)
    for _index in range(5):
        with telemetry.start_span("old") as old:
            pass
    database.clock = lambda: now
    with telemetry.start_span("new", parent=old) as child:
        pass
    assert read(database, old)[0].span_id == child.span_id
    assert repository.purge_expired(now=now).removed == 0
    with database.connect() as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_retention_backlog_limit(database: Database, now: datetime) -> None:
    repository = SpanRepository(database, context="local-telemetry")
    past = now - timedelta(days=8)
    for index in range(5):
        repository.insert(
            SpanRecord(
                trace_id=f"{index + 1:032x}",
                span_id="1" * 16,
                name="old",
                kind="internal",
                started_at=past,
                ended_at=past,
                duration_ms=0.0,
                status="ok",
            )
        )
    result = repository.purge_expired(now=now, limit=2)
    assert result.removed == 2 and result.detached_links == 0
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM spans").fetchone()[0] == 3


@pytest.mark.parametrize("flags", [-1, 256, True])
def test_span_context_validates_flags(flags: int) -> None:
    with pytest.raises(ValidationError):
        SpanContext(trace_id="a" * 32, span_id="b" * 16, trace_flags=flags)


def test_absent_sibling_in_isolated_subprocess(tmp_path: Path) -> None:
    program = """
import importlib.metadata
import json
import sys
from pathlib import Path
from unipulse.db import Database
from unipulse.telemetry import Telemetry
original = importlib.metadata.distribution
def absent(name):
    if name == 'traceguard':
        raise importlib.metadata.PackageNotFoundError(name)
    return original(name)
importlib.metadata.distribution = absent
root = Path(sys.argv[1])
database = Database(root / 'isolation.sqlite3')
database.initialize()
telemetry = Telemetry(database, traceguard_path=root / 'missing')
with telemetry.start_span('isolated') as context:
    pass
with database.connect() as connection:
    count = connection.execute('SELECT count(*) FROM spans').fetchone()[0]
print(json.dumps({'rows': count, 'bridge': telemetry.bridge_available,
    'traceguard_imported': 'traceguard' in sys.modules,
    'diagnostics': [code.value for code in telemetry.diagnostics]}))
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", program, str(tmp_path)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "rows": 1,
        "bridge": False,
        "traceguard_imported": False,
        "diagnostics": ["bridge_unavailable"],
    }
    assert result.stderr.count("bridge_unavailable") == 1


def declared_adapter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bridge: object,
) -> tuple[Path, list[str]]:
    import importlib.metadata
    import importlib.util
    from importlib.machinery import ModuleSpec

    package = tmp_path / "traceguard"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "adapter.py").write_text("")
    metadata = tmp_path / "traceguard-0.0.0.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Name: traceguard\nVersion: 0.0.0\n")
    (metadata / "entry_points.txt").write_text(
        "[unipulse.telemetry]\ntraceguard=traceguard.adapter:make_bridge\n"
    )
    distribution = importlib.metadata.PathDistribution(metadata)
    original_distribution = importlib.metadata.distribution
    original_spec = importlib.util.find_spec
    original_import = importlib.import_module
    module = ModuleType("traceguard.adapter")
    module.__file__ = str(package / "adapter.py")

    def make_bridge() -> object:
        return bridge

    module.make_bridge = make_bridge
    calls: list[str] = []

    def find_distribution(name: str) -> importlib.metadata.Distribution:
        return distribution if name == "traceguard" else original_distribution(name)

    def find_spec(name: str, package_name: str | None = None) -> ModuleSpec | None:
        if name == "traceguard":
            return ModuleSpec(name, loader=None, origin=str(package / "__init__.py"))
        if name == "traceguard.adapter":
            return ModuleSpec(name, loader=None, origin=str(package / "adapter.py"))
        return original_spec(name, package_name)

    def import_module(name: str, package_name: str | None = None) -> ModuleType:
        if name == "traceguard.adapter":
            calls.append(name)
            return module
        return original_import(name, package_name)

    monkeypatch.setattr(importlib.metadata, "distribution", find_distribution)
    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(importlib, "import_module", import_module)
    return package, calls


def test_declared_adapter_discovery_checks_signatures(
    database: Database,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bridge = CompatibleBridge()
    package, imports = declared_adapter(tmp_path, monkeypatch, bridge)
    before = tuple(sys.path)
    telemetry = Telemetry(database, traceguard_path=package.parent)
    assert imports == []
    with telemetry.start_span("discovered") as context:
        pass
    assert imports == ["traceguard.adapter"]
    assert telemetry.bridge_available and len(bridge.records) == 1
    assert tuple(sys.path) == before
    assert read(database, context)[0].attributes["bridge_span_id"] == "123456789"


def test_import_failure_degrades_without_exception_payload(
    database: Database,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import importlib

    package, _ = declared_adapter(tmp_path, monkeypatch, CompatibleBridge())
    calls = 0

    def fail_import(name: str, package_name: str | None = None) -> ModuleType:
        nonlocal calls
        calls += 1
        raise ImportError(CANARY)

    monkeypatch.setattr(importlib, "import_module", fail_import)
    telemetry = Telemetry(database, traceguard_path=package.parent)
    with telemetry.start_span("failure") as first:
        pass
    with telemetry.start_span("failure") as second:
        pass
    assert calls == 1
    assert len(read(database, first)) == len(read(database, second)) == 1
    assert telemetry.diagnostics == (DiagnosticCode.BRIDGE_UNAVAILABLE,)
    assert CANARY not in caplog.text
    assert caplog.text.count("bridge_unavailable") == 1


def test_untrusted_location_rejected_before_import(
    database: Database,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib.util
    from importlib.machinery import ModuleSpec

    package, imports = declared_adapter(tmp_path, monkeypatch, CompatibleBridge())

    def outside_spec(name: str, package_name: str | None = None) -> ModuleSpec:
        return ModuleSpec(name, loader=None, origin=str(tmp_path / "outside.py"))

    monkeypatch.setattr(importlib.util, "find_spec", outside_spec)
    telemetry = Telemetry(database, traceguard_path=package.parent)
    with telemetry.start_span("untrusted") as context:
        pass
    assert imports == []
    assert not telemetry.bridge_available
    assert len(read(database, context)) == 1


def test_invalid_bridge_return_never_leaks(
    database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    class InvalidBridge:
        def export_span(self, *, span: SpanRecord) -> object:
            return {"trace_id": CANARY, "span_id": CANARY}

    telemetry = Telemetry(database, bridge=InvalidBridge())
    with telemetry.start_span("invalid.mapping") as context:
        pass
    row = read(database, context)[0]
    assert row.trace_id == context.trace_id and "bridge_trace_id" not in row.attributes
    assert telemetry.diagnostics == (DiagnosticCode.BRIDGE_FAILED,)
    assert CANARY not in caplog.text + row.model_dump_json()


@pytest.mark.asyncio
async def test_async_exception_survives_telemetry_failure(database: Database) -> None:
    telemetry = Telemetry(database, backend="local", writer=FailingWriter())
    error = RuntimeError(CANARY)

    @telemetry.trace_call("async.failure")
    async def work() -> None:
        await asyncio.sleep(0)
        raise error

    with pytest.raises(RuntimeError) as caught:
        await work()
    assert caught.value is error and telemetry.current is None


@pytest.mark.parametrize("exception", [KeyboardInterrupt, SystemExit, asyncio.CancelledError])
def test_baseexception_from_writer_is_not_swallowed(
    database: Database,
    exception: type[BaseException],
) -> None:
    original = exception()

    class InterruptWriter(FailingWriter):
        def insert(self, span: SpanRecord) -> None:
            raise original

    telemetry = Telemetry(database, backend="local", writer=InterruptWriter())
    with pytest.raises(exception) as caught:
        with telemetry.start_span("writer.interrupt"):
            pass
    assert caught.value is original and telemetry.current is None


def test_usage_rejects_atomic_overflow_and_boolean_counts(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("usage") as context:
        telemetry.record_usage(input_tokens=10, output_tokens=2)
        telemetry.record_usage(input_tokens=3, output_tokens=-1)
        telemetry.record_usage(input_tokens=True)
        telemetry.record_usage(input_tokens=9223372036854775807)
    row = read(database, context)[0]
    assert row.attributes["input_tokens"] == 10 and row.attributes["output_tokens"] == 2
    telemetry.record_usage()
    assert telemetry.diagnostics == (DiagnosticCode.INVALID_USAGE,)


def test_clock_failures_do_not_change_business_result(
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import unipulse.telemetry as module

    def fail_clock() -> float:
        raise RuntimeError(CANARY)

    monkeypatch.setattr(module.time, "perf_counter", fail_clock)
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("clock.failure") as context:
        result = 42
    assert result == 42 and telemetry.current is None
    row = read(database, context)[0]
    assert row.duration_ms == 0 and row.attributes["outcome"] == "degraded"
    assert telemetry.diagnostics == (DiagnosticCode.CLOCK_FAILED,)


@pytest.mark.asyncio
async def test_async_writer_runs_off_loop_with_bounded_concurrency(database: Database) -> None:
    from threading import Event, Lock, get_ident

    entered = Event()
    release = Event()
    main_thread = get_ident()

    class MeasuringWriter:
        def __init__(self) -> None:
            self.lock = Lock()
            self.active = 0
            self.peak = 0
            self.threads: set[int] = set()

        def insert(self, span: SpanRecord) -> None:
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
                self.threads.add(get_ident())
                if self.active == 4:
                    entered.set()
            try:
                if not release.wait(timeout=5):
                    raise RuntimeError("worker timeout")
            finally:
                with self.lock:
                    self.active -= 1

        def purge_expired(self, *, now: datetime, limit: int = 100) -> SpanCleanupResult:
            return SpanCleanupResult(removed=0, detached_links=0)

    writer = MeasuringWriter()
    telemetry = Telemetry(database, backend="local", writer=writer)

    @telemetry.trace_call("bounded.async")
    async def work(value: int) -> int:
        return value

    tasks = [asyncio.create_task(work(index)) for index in range(8)]
    try:
        assert await asyncio.to_thread(entered.wait, 3)
        assert telemetry.current is None
    finally:
        release.set()
        results = await asyncio.gather(*tasks)
    assert results == list(range(8))
    assert writer.peak == 4 and writer.active == 0
    assert main_thread not in writer.threads
    assert telemetry.diagnostics == ()


def test_valid_distinct_wire_contexts_conflict(database: Database) -> None:
    telemetry = Telemetry(database, backend="local")
    with pytest.raises(TraceContextConflict):
        telemetry.resolve_parent(PARENT, "01" + PARENT[2:] + "-opaque")
