import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from unipulse.db import Database, transaction
from unipulse.models import Principal

WINDOW_US = 60_000_000
CLEANUP_LIMIT = 1000
BucketName = Literal[
    "auth_ip",
    "request_ip",
    "request_subject",
    "chat_ip",
    "chat_subject",
    "health_ip",
    "telegram_sender",
]
RequestKind = Literal["auth", "request", "chat", "health"]
McpMethod = Literal[
    "initialize", "notifications/initialized", "server/discover", "tools/list", "tools/call"
]
ToolName = Literal["attendance_calculate", "schedule_conflicts", "calendar_export", "campus_ask"]
LIMITS: dict[BucketName, int] = {
    "auth_ip": 5,
    "request_ip": 120,
    "request_subject": 60,
    "chat_ip": 30,
    "chat_subject": 10,
    "health_ip": 120,
    "telegram_sender": 10,
}


@dataclass(frozen=True)
class Bucket:
    name: BucketName
    identity: str = field(repr=False)
    cost: int = 1

    def __post_init__(self) -> None:
        if (
            self.name not in LIMITS
            or type(self.identity) is not str
            or not 1 <= len(self.identity) <= 256
        ):
            raise ValueError("Invalid rate scope.")
        if type(self.cost) is not int or not 1 <= self.cost <= LIMITS[self.name]:
            raise ValueError("Invalid rate cost.")

    @property
    def key(self) -> str:
        return hashlib.sha256((self.name + "\0" + self.identity).encode()).hexdigest()


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    retry_after: int = 0


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after
        super().__init__("Request limit reached.")


def http_buckets(
    kind: RequestKind, ip: str, principal: Principal | None = None
) -> tuple[Bucket, ...]:
    if kind == "auth":
        return (Bucket("auth_ip", ip),)
    if kind == "health":
        return (Bucket("health_ip", ip),)
    if kind not in ("request", "chat"):
        raise ValueError("Invalid request cost.")
    result = [Bucket("request_ip", ip)]
    if principal is not None:
        result.append(Bucket("request_subject", str(principal.subject)))
    if kind == "chat":
        result.append(Bucket("chat_ip", ip))
        if principal is not None:
            result.append(Bucket("chat_subject", str(principal.subject)))
    return tuple(result)


def mcp_buckets(
    method: McpMethod, name: ToolName | None, ip: str, principal: Principal
) -> tuple[Bucket, ...]:
    if method not in (
        "initialize",
        "notifications/initialized",
        "server/discover",
        "tools/list",
        "tools/call",
    ):
        raise ValueError("Unvalidated MCP method.")
    if method == "tools/call":
        if name not in (
            "attendance_calculate",
            "schedule_conflicts",
            "calendar_export",
            "campus_ask",
        ):
            raise ValueError("Unvalidated MCP tool.")
    elif name is not None:
        raise ValueError("Unexpected MCP tool.")
    return http_buckets(
        "chat" if method == "tools/call" and name == "campus_ask" else "request", ip, principal
    )


def telegram_buckets(verified_sender: str) -> tuple[Bucket, ...]:
    return (Bucket("telegram_sender", verified_sender),)


class RateLimiter:
    """Shared SQLite admission; callers supply only trusted, validated cost scopes."""

    def __init__(self, database: Database, *, clock: Callable[[], datetime] | None = None) -> None:
        self.database = database
        self.clock = clock if clock is not None else database.clock

    def _timestamp(self) -> int:
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Invalid limiter clock.")
        value = (now.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(
            microseconds=1
        )
        if value < 0:
            raise ValueError("Invalid limiter clock.")
        return value

    def charge(self, buckets: Sequence[Bucket]) -> RateDecision:
        if not 1 <= len(buckets) <= 4 or any(not isinstance(bucket, Bucket) for bucket in buckets):
            raise ValueError("Invalid rate scopes.")
        if len({bucket.key for bucket in buckets}) != len(buckets):
            raise ValueError("Duplicate rate scope.")
        raw_now = self._timestamp()
        with self.database.connect() as connection, transaction(connection):
            last_tick: int = connection.execute(
                "SELECT last_tick_us FROM rate_clock WHERE singleton=1"
            ).fetchone()[0]
            now = max(raw_now, last_tick)
            connection.execute("UPDATE rate_clock SET last_tick_us=? WHERE singleton=1", (now,))
            connection.execute(
                "DELETE FROM rate_events WHERE id IN (SELECT id FROM rate_events "
                "WHERE timestamp_us<=? ORDER BY timestamp_us,id LIMIT ?)",
                (now - WINDOW_US, CLEANUP_LIMIT),
            )
            retry = 0
            for bucket in buckets:
                count: int = connection.execute(
                    "SELECT count(*) FROM rate_events WHERE key_hash=? AND timestamp_us>?",
                    (bucket.key, now - WINDOW_US),
                ).fetchone()[0]
                limit = LIMITS[bucket.name]
                if count + bucket.cost > limit:
                    offset = count + bucket.cost - limit - 1
                    oldest: int = connection.execute(
                        "SELECT timestamp_us FROM rate_events WHERE key_hash=? AND timestamp_us>? "
                        "ORDER BY timestamp_us,id LIMIT 1 OFFSET ?",
                        (bucket.key, now - WINDOW_US, offset),
                    ).fetchone()[0]
                    retry = max(retry, (oldest + WINDOW_US - now + 999999) // 1_000_000)
                else:
                    connection.executemany(
                        "INSERT INTO rate_events(key_hash,timestamp_us) VALUES(?,?)",
                        [(bucket.key, now)] * bucket.cost,
                    )
            return RateDecision(allowed=retry == 0, retry_after=retry)


@dataclass
class DeferredAdmission:
    limiter: RateLimiter
    ip: str = field(repr=False)
    principal: Principal | None = field(repr=False)
    transport: Literal["mcp", "telegram"]
    finished: bool = False

    def reserve(self, buckets: Sequence[Bucket]) -> RateDecision:
        if self.finished:
            raise ValueError("Admission already finalized.")
        self.finished = True
        return self.limiter.charge(buckets)

    def fallback(self) -> RateDecision:
        return self.reserve(http_buckets("request", self.ip, self.principal))

    def mcp(self, method: McpMethod, name: ToolName | None) -> RateDecision:
        if self.transport != "mcp" or self.principal is None:
            raise ValueError("Verified MCP principal required.")
        return self.reserve(mcp_buckets(method, name, self.ip, self.principal))

    def telegram(self, verified_sender: str, principal: Principal | None) -> RateDecision:
        if self.transport != "telegram":
            raise ValueError("Verified Telegram dispatch required.")
        return self.reserve(
            (*http_buckets("request", self.ip, principal), *telegram_buckets(verified_sender))
        )
