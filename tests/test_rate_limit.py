import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import cast

import pytest

from unipulse.api.rate_limit import (
    CLEANUP_LIMIT,
    LIMITS,
    Bucket,
    BucketName,
    RateLimiter,
    http_buckets,
    mcp_buckets,
    telegram_buckets,
)
from unipulse.db import SCHEMA_VERSION, Database
from unipulse.models import Principal


@dataclass
class Clock:
    value: datetime

    def __call__(self) -> datetime:
        return self.value


def rows(database: Database, bucket: Bucket) -> int:
    with database.connect() as connection:
        value: int = connection.execute(
            "SELECT count(*) FROM rate_events WHERE key_hash=?", (bucket.key,)
        ).fetchone()[0]
        return value


@pytest.mark.parametrize("name", list(LIMITS))
def test_exact_bucket_limit_retry_ceil_and_sixty_second_boundary(
    database: Database, now: datetime, name: BucketName
) -> None:
    clock = Clock(now)
    limiter = RateLimiter(database, clock=clock)
    bucket = Bucket(name, "synthetic-identity")
    for _ in range(LIMITS[name]):
        assert limiter.charge([bucket]).allowed
    denied = limiter.charge([bucket])
    assert not denied.allowed and denied.retry_after == 60
    assert rows(database, bucket) == LIMITS[name]
    clock.value = now + timedelta(seconds=59, microseconds=1)
    assert limiter.charge([bucket]).retry_after == 1
    clock.value = now + timedelta(seconds=60)
    assert limiter.charge([bucket]).allowed and rows(database, bucket) == 1


def test_denied_chat_still_charges_every_other_available_bucket(
    database: Database, principal: Principal
) -> None:
    limiter = RateLimiter(database)
    buckets = http_buckets("chat", "192.0.2.1", principal)
    for _ in range(10):
        assert limiter.charge(buckets).allowed
    for _ in range(50):
        assert not limiter.charge(buckets).allowed
    by_name = {bucket.name: rows(database, bucket) for bucket in buckets}
    assert by_name == {"request_ip": 60, "request_subject": 60, "chat_ip": 30, "chat_subject": 10}
    assert not limiter.charge(buckets).allowed
    assert rows(database, buckets[0]) == 61
    assert all(rows(database, bucket) <= LIMITS[bucket.name] for bucket in buckets)


def test_multiple_full_buckets_return_longest_retry_after(
    database: Database, now: datetime, principal: Principal
) -> None:
    clock = Clock(now)
    limiter = RateLimiter(database, clock=clock)
    subject = Bucket("chat_subject", str(principal.subject))
    ip = Bucket("chat_ip", "192.0.2.1")
    for _ in range(10):
        limiter.charge([subject])
    clock.value += timedelta(seconds=20)
    for _ in range(30):
        limiter.charge([ip])
    clock.value += timedelta(seconds=10)
    assert limiter.charge([subject, ip]).retry_after == 50


def test_atomic_limit_race_across_independent_instances(database: Database) -> None:
    barrier = Barrier(16)
    bucket = Bucket("auth_ip", "192.0.2.1")

    def attempt(index: int) -> bool:
        own = RateLimiter(Database(database.path, clock=database.clock))
        barrier.wait(timeout=5)
        return own.charge([bucket]).allowed

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(attempt, range(16)))
    assert sum(results) == 5 and rows(database, bucket) == 5
    assert not RateLimiter(Database(database.path, clock=database.clock)).charge([bucket]).allowed


def test_clock_rollback_never_reopens_capacity(database: Database, now: datetime) -> None:
    clock = Clock(now)
    limiter = RateLimiter(database, clock=clock)
    bucket = Bucket("auth_ip", "192.0.2.1")
    for _ in range(5):
        limiter.charge([bucket])
    clock.value -= timedelta(days=1)
    assert limiter.charge([bucket]).retry_after == 60
    clock.value = now + timedelta(seconds=59)
    assert limiter.charge([bucket]).retry_after == 1
    clock.value += timedelta(seconds=1)
    assert limiter.charge([bucket]).allowed


@pytest.mark.parametrize("value", [None, datetime(2026, 1, 1), datetime(1969, 1, 1, tzinfo=UTC)])
def test_invalid_clock_fails_before_mutation(database: Database, value: object) -> None:
    limiter = RateLimiter(database, clock=lambda: cast(datetime, value))
    with pytest.raises(ValueError):
        limiter.charge([Bucket("auth_ip", "192.0.2.1")])
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM rate_events").fetchone()[0] == 0
        assert connection.execute("SELECT last_tick_us FROM rate_clock").fetchone()[0] == 0


def test_multi_bucket_storage_failure_rolls_back_all_charges_and_clock(database: Database) -> None:
    first, second = Bucket("request_ip", "192.0.2.1"), Bucket("chat_ip", "192.0.2.1")
    with database.connect() as connection:
        connection.execute(
            "CREATE TRIGGER fail_charge BEFORE INSERT ON rate_events WHEN NEW.key_hash='"
            + second.key
            + "' BEGIN SELECT RAISE(ABORT,'synthetic rollback'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        RateLimiter(database).charge([first, second])
    assert rows(database, first) == rows(database, second) == 0
    with database.connect() as connection:
        assert connection.execute("SELECT last_tick_us FROM rate_clock").fetchone()[0] == 0


def test_cleanup_is_bounded_and_stale_rows_do_not_count(database: Database) -> None:
    bucket = Bucket("request_ip", "192.0.2.1")
    with database.connect() as connection:
        connection.executemany(
            "INSERT INTO rate_events(key_hash,timestamp_us) VALUES(?,0)",
            [(bucket.key,)] * (CLEANUP_LIMIT + 7),
        )
    assert RateLimiter(database).charge([bucket]).allowed
    assert rows(database, bucket) == 8
    with database.connect() as connection:
        assert (
            connection.execute("SELECT count(*) FROM rate_events WHERE timestamp_us=0").fetchone()[
                0
            ]
            == 7
        )


def test_future_mcp_policy_requires_validated_method_and_shares_rest_costs(
    database: Database, principal: Principal
) -> None:
    ip = "192.0.2.1"
    assert mcp_buckets("tools/call", "campus_ask", ip, principal) == http_buckets(
        "chat", ip, principal
    )
    for method in ("initialize", "notifications/initialized", "server/discover", "tools/list"):
        assert mcp_buckets(method, None, ip, principal) == http_buckets("request", ip, principal)
    assert mcp_buckets("tools/call", "attendance_calculate", ip, principal) == http_buckets(
        "request", ip, principal
    )
    with pytest.raises(ValueError):
        mcp_buckets("tools/list", "campus_ask", ip, principal)
    with pytest.raises(ValueError):
        mcp_buckets("tools/call", None, ip, principal)
    limiter = RateLimiter(database)
    for _ in range(10):
        assert limiter.charge(http_buckets("chat", ip, principal)).allowed
    assert not limiter.charge(mcp_buckets("tools/call", "campus_ask", ip, principal)).allowed


def test_telegram_verified_sender_policy_is_shared_persistently(database: Database) -> None:
    first, second = (
        RateLimiter(database),
        RateLimiter(Database(database.path, clock=database.clock)),
    )
    for _ in range(10):
        assert first.charge(telegram_buckets("opaque-verified-sender")).allowed
    assert not second.charge(telegram_buckets("opaque-verified-sender")).allowed
    assert second.charge(telegram_buckets("another-verified-sender")).allowed


@pytest.mark.parametrize("cost", [True, 0, -1, 6])
def test_invalid_cost_is_not_silently_truncated(cost: int) -> None:
    with pytest.raises(ValueError):
        Bucket("auth_ip", "192.0.2.1", cost)


def test_no_raw_identities_in_storage_and_duplicate_scopes_rejected(database: Database) -> None:
    bucket = Bucket("request_ip", "192.0.2.123")
    RateLimiter(database).charge([bucket])
    with database.connect() as connection:
        assert "192.0.2.123" not in str(
            [tuple(row) for row in connection.execute("SELECT * FROM rate_events")]
        )
    with pytest.raises(ValueError):
        RateLimiter(database).charge([bucket, bucket])


def test_three_to_four_migration_and_idempotency(tmp_path: Path) -> None:
    from unipulse.db import _CACHE_SCHEMA, _RAG_SCHEMA, _SCHEMA

    path = tmp_path / "legacy-three.sqlite3"
    with sqlite3.connect(path) as connection:
        for statement in (*_SCHEMA, *_RAG_SCHEMA, *_CACHE_SCHEMA):
            connection.execute(statement)
        connection.execute("CREATE TABLE preserved(value TEXT)")
        connection.execute("INSERT INTO preserved VALUES('synthetic sentinel')")
        connection.execute("PRAGMA user_version=3")
    database = Database(path)
    database.initialize()
    database.initialize()
    with database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert (
            connection.execute("SELECT value FROM preserved").fetchone()[0] == "synthetic sentinel"
        )
        assert connection.execute("SELECT count(*) FROM rate_clock").fetchone()[0] == 1


def test_failed_rate_migration_preserves_schema_three(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import unipulse.db as module

    path = tmp_path / "legacy-three.sqlite3"
    with sqlite3.connect(path) as connection:
        for statement in (*module._SCHEMA, *module._RAG_SCHEMA, *module._CACHE_SCHEMA):
            connection.execute(statement)
        connection.execute("PRAGMA user_version=3")
    monkeypatch.setattr(module, "_RATE_SCHEMA", module._RATE_SCHEMA + ("INVALID SQL",))
    with pytest.raises(sqlite3.OperationalError):
        Database(path).initialize()
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
        assert (
            connection.execute(
                "SELECT count(*) FROM sqlite_master WHERE name LIKE 'rate_%'"
            ).fetchone()[0]
            == 0
        )
