import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Literal, cast
from uuid import uuid4

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from unipulse.api.dependencies import ApiServices, Services, ServiceUnavailable
from unipulse.api.middleware import IngressError
from unipulse.api.rate_limit import DeferredAdmission, RateLimitExceeded
from unipulse.auth import (
    TELEGRAM_TOKEN_PATTERN,
    VerifiedTelegramChannel,
    telegram_principal,
    verify_telegram_channel,
)
from unipulse.config import Settings
from unipulse.db import Database, transaction, utc_text
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import ApiErrorResponse
from unipulse.telemetry import ParentPolicy, SpanContext, parse_traceparent

SECRET_HEADER = b"x-telegram-bot-api-secret-token"
MAX_PENDING = 1000
LEASE_SECONDS = 60
DELIVERY_SECONDS = 300
RESPONSE_MAX_BYTES = 64 * 1024
HELP = "Ask a question with /ask or plain text (up to 500 characters). Roles cannot be changed."
TOO_LONG = "Please shorten your question to 500 characters or fewer."
UNAVAILABLE = "The answer service is temporarily unavailable. Please try again."
router = APIRouter()
ErrorHandler = Callable[[Request, Exception], Awaitable[Response]]
IGNORED_FIELDS = frozenset(
    {
        "edited_message",
        "channel_post",
        "edited_channel_post",
        "business_connection",
        "business_message",
        "edited_business_message",
        "deleted_business_messages",
        "message_reaction",
        "message_reaction_count",
        "inline_query",
        "chosen_inline_result",
        "callback_query",
        "shipping_query",
        "pre_checkout_query",
        "purchased_paid_media",
        "poll",
        "poll_answer",
        "my_chat_member",
        "chat_member",
        "chat_join_request",
        "chat_boost",
        "removed_chat_boost",
        "widget_query",
        "shared_widget_query",
    }
)


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise DomainError(ErrorCode.VALIDATION)
    return cast(dict[str, object], value)


def _integer(value: object, *, minimum: int = 1) -> int:
    if type(value) is not int or not minimum <= value <= 2**52 - 1:
        raise DomainError(ErrorCode.VALIDATION)
    return value


def _pairs(values: list[tuple[str, object]]) -> dict[str, object]:
    if len({key for key, _ in values}) != len(values):
        raise ValueError("Ambiguous JSON.")
    return dict(values)


def _constant(value: str) -> None:
    raise ValueError("Nonfinite JSON.")


@dataclass(frozen=True, repr=False)
class Incoming:
    update_id: int
    chat_id: int | None = None
    sender_id: int | None = None
    question: str | None = None
    reply: str | None = None


def parse_update(body: bytes) -> Incoming:
    try:
        value: object = json.loads(body, object_pairs_hook=_pairs, parse_constant=_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise IngressError(400, "malformed_json") from None
    update = _object(value)
    identifier = _integer(update.get("update_id"), minimum=0)
    if sum(key in update for key in IGNORED_FIELDS | {"message"}) != 1:
        raise DomainError(ErrorCode.VALIDATION)
    if "message" not in update:
        if not any(
            key in IGNORED_FIELDS and isinstance(item, dict) for key, item in update.items()
        ):
            raise DomainError(ErrorCode.VALIDATION)
        return Incoming(identifier)
    message = _object(update["message"])
    chat = _object(message.get("chat"))
    if chat.get("type") in ("group", "supergroup", "channel"):
        return Incoming(identifier)
    if chat.get("type") != "private":
        raise DomainError(ErrorCode.VALIDATION)
    sender = _object(message.get("from"))
    if sender.get("is_bot") is True or "via_bot" in message:
        return Incoming(identifier)
    if sender.get("is_bot") is not False:
        raise DomainError(ErrorCode.VALIDATION)
    chat_id, sender_id = _integer(chat.get("id")), _integer(sender.get("id"))
    if chat_id != sender_id:
        raise DomainError(ErrorCode.VALIDATION)
    text = message.get("text")
    if text is None:
        return Incoming(identifier)
    if not isinstance(text, str):
        raise DomainError(ErrorCode.VALIDATION)
    try:
        text.encode("utf-8")
    except UnicodeError:
        raise DomainError(ErrorCode.VALIDATION) from None
    question = text.strip()
    if question == "/ask" or question.startswith(("/ask ", "/ask\n", "/ask\t")):
        question = question[4:].strip()
    elif question.startswith("/"):
        return Incoming(identifier, chat_id, sender_id, "", HELP)
    if not question:
        return Incoming(identifier, chat_id, sender_id, "", HELP)
    if len(question) > 500:
        return Incoming(identifier, chat_id, sender_id, "", TOO_LONG)
    return Incoming(identifier, chat_id, sender_id, question)


def split_text(text: str) -> tuple[str, ...]:
    if not text or len(text) > 16384:
        raise ValueError("Invalid reply size.")
    parts: list[str] = []
    while text:
        units, boundary = 0, 0
        for character in text:
            width = 2 if ord(character) > 0xFFFF else 1
            if units + width > 4095:
                break
            units += width
            boundary += 1
        for citation in re.finditer(r"\[[A-Z0-9_-]{1,64}:p\.[1-9][0-9]*\]", text):
            if citation.start() < boundary < citation.end():
                boundary = citation.start()
                break
        if boundary == 0 or len(parts) >= 8:
            raise ValueError("Invalid reply size.")
        parts.append(text[:boundary])
        text = text[boundary:]
    return tuple(parts)


class QueueFull(Exception):
    pass


class LeaseLost(Exception):
    pass


class CorpusChanged(Exception):
    pass


@dataclass(frozen=True, repr=False)
class Delivery:
    update_id: int
    chat_id: int
    sender_id: int
    question: str
    parts: tuple[str, ...] | None
    next_part: int
    attempts: int
    generation_attempts: int
    deadline: str
    traceparent: str | None
    owner: str
    corpus_generation: int | None = None


class TelegramStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    def accept(self, incoming: Incoming, subject: str | None, traceparent: str | None) -> bool:
        now = self.database.clock()
        stamp = utc_text(now)
        with self.database.connect() as connection, transaction(connection):
            if connection.execute(
                "SELECT 1 FROM telegram_updates WHERE update_id=?", (incoming.update_id,)
            ).fetchone():
                return False
            if (
                incoming.sender_id is not None
                and connection.execute(
                    "SELECT count(*) FROM telegram_updates WHERE state IN ('pending','leased')"
                ).fetchone()[0]
                >= MAX_PENDING
            ):
                raise QueueFull()
            state = "ignored" if incoming.sender_id is None else "pending"
            connection.execute(
                "INSERT INTO telegram_updates(update_id,chat_id,sender_id,subject,question,state,"
                "created_at,terminal_at,traceparent) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    incoming.update_id,
                    incoming.chat_id,
                    incoming.sender_id,
                    subject,
                    incoming.question,
                    state,
                    stamp,
                    stamp if state == "ignored" else None,
                    traceparent,
                ),
            )
            if state == "pending":
                parts = (
                    json.dumps(split_text(incoming.reply), ensure_ascii=False)
                    if incoming.reply
                    else None
                )
                connection.execute(
                    "INSERT INTO telegram_outbox(update_id,parts_json,next_attempt_at,"
                    "deadline,state) "
                    "VALUES(?,?,?,?,'pending')",
                    (
                        incoming.update_id,
                        parts,
                        stamp,
                        utc_text(now + timedelta(seconds=DELIVERY_SECONDS)),
                    ),
                )
        return True

    def claim(self) -> Delivery | None:
        now = self.database.clock()
        stamp = utc_text(now)
        owner = uuid4().hex
        with self.database.connect() as connection, transaction(connection):
            row = connection.execute(
                "SELECT u.*,o.parts_json,o.next_part,o.attempts,o.deadline,o.corpus_generation "
                "FROM telegram_updates u "
                "JOIN telegram_outbox o USING(update_id) WHERE u.state IN ('pending','leased') "
                "AND (u.lease_until IS NULL OR u.lease_until<=?) "
                "AND (o.next_attempt_at<=? OR o.deadline<=?) ORDER BY u.update_id LIMIT 1",
                (stamp, stamp, stamp),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE telegram_updates SET state='leased',lease_owner=?,lease_until=? "
                "WHERE update_id=?",
                (owner, utc_text(now + timedelta(seconds=LEASE_SECONDS)), row["update_id"]),
            )
            parts: tuple[str, ...] | None = None
            if row["parts_json"] is not None:
                raw: object = json.loads(row["parts_json"])
                if not isinstance(raw, list) or not all(isinstance(part, str) for part in raw):
                    raise ValueError("Invalid stored reply.")
                parts = tuple(cast(list[str], raw))
            return Delivery(
                row["update_id"],
                row["chat_id"],
                row["sender_id"],
                row["question"],
                parts,
                row["next_part"],
                row["attempts"],
                row["generation_attempts"],
                row["deadline"],
                row["traceparent"],
                owner,
                corpus_generation=row["corpus_generation"],
            )

    def _fence(self, delivery: Delivery) -> tuple[int, str, str]:
        return delivery.update_id, delivery.owner, utc_text(self.database.clock())

    def release(self, delivery: Delivery, *, delay: int = 0) -> None:
        with self.database.connect() as connection, transaction(connection):
            changed = connection.execute(
                "UPDATE telegram_updates SET state='pending',lease_owner=NULL,lease_until=NULL "
                "WHERE update_id=? AND lease_owner=? AND state='leased'",
                self._fence(delivery)[:2],
            ).rowcount
            if changed:
                connection.execute(
                    "UPDATE telegram_outbox SET next_attempt_at=? WHERE update_id=?",
                    (
                        utc_text(self.database.clock() + timedelta(seconds=delay)),
                        delivery.update_id,
                    ),
                )

    def generation_started(self, delivery: Delivery) -> None:
        with self.database.connect() as connection, transaction(connection):
            if (
                connection.execute(
                    "UPDATE telegram_updates SET generation_attempts=generation_attempts+1 "
                    "WHERE update_id=? AND lease_owner=? AND lease_until>? "
                    "AND generation_attempts<3",
                    self._fence(delivery),
                ).rowcount
                != 1
            ):
                raise LeaseLost()

    def save_parts(
        self, delivery: Delivery, parts: tuple[str, ...], *, corpus_generation: int | None = None
    ) -> None:
        with self.database.connect() as connection, transaction(connection):
            if not connection.execute(
                "SELECT 1 FROM telegram_updates WHERE update_id=? "
                "AND lease_owner=? AND lease_until>?",
                self._fence(delivery),
            ).fetchone():
                raise LeaseLost()
            connection.execute(
                "UPDATE telegram_outbox SET parts_json=?,corpus_generation=? WHERE update_id=?",
                (json.dumps(parts, ensure_ascii=False), corpus_generation, delivery.update_id),
            )

    def invalidate_parts(self, delivery: Delivery) -> None:
        with self.database.connect() as connection, transaction(connection):
            if (
                connection.execute(
                    "UPDATE telegram_updates SET state='pending',lease_owner=NULL,lease_until=NULL "
                    "WHERE update_id=? AND lease_owner=? AND lease_until>? AND state='leased'",
                    self._fence(delivery),
                ).rowcount
                != 1
            ):
                raise LeaseLost()
            connection.execute(
                "UPDATE telegram_outbox SET parts_json=NULL,corpus_generation=NULL "
                "WHERE update_id=?",
                (delivery.update_id,),
            )

    def sending(self, delivery: Delivery, *, corpus_generation: int | None = None) -> bool:
        with self.database.connect() as connection, transaction(connection):
            if not connection.execute(
                "SELECT 1 FROM telegram_updates WHERE update_id=? "
                "AND lease_owner=? AND lease_until>?",
                self._fence(delivery),
            ).fetchone():
                raise LeaseLost()
            if (
                corpus_generation is not None
                and connection.execute(
                    "SELECT generation FROM corpus_state WHERE singleton=1"
                ).fetchone()[0]
                != corpus_generation
            ):
                raise CorpusChanged()
            return (
                connection.execute(
                    "UPDATE telegram_outbox SET attempts=attempts+1,"
                    "total_attempts=total_attempts+1 "
                    "WHERE update_id=? AND attempts<3",
                    (delivery.update_id,),
                ).rowcount
                == 1
            )

    def finish(
        self,
        delivery: Delivery,
        outcome: Literal["sent", "send_failed", "deadline", "generation_failed"],
    ) -> None:
        state = "delivered" if outcome == "sent" else "dead"
        with self.database.connect() as connection, transaction(connection):
            if (
                connection.execute(
                    "UPDATE telegram_updates SET state=?,terminal_at=?,lease_owner=NULL,"
                    "lease_until=NULL "
                    "WHERE update_id=? AND lease_owner=? AND lease_until>?",
                    (state, utc_text(self.database.clock()), *self._fence(delivery)),
                ).rowcount
                != 1
            ):
                raise LeaseLost()
            connection.execute(
                "UPDATE telegram_outbox SET state=?,outcome=?,next_part=next_part+? "
                "WHERE update_id=?",
                (state, outcome, 1 if outcome == "sent" else 0, delivery.update_id),
            )

    def advance(self, delivery: Delivery, part_count: int) -> None:
        if delivery.next_part + 1 == part_count:
            self.finish(delivery, "sent")
            return
        with self.database.connect() as connection, transaction(connection):
            if not connection.execute(
                "SELECT 1 FROM telegram_updates WHERE update_id=? "
                "AND lease_owner=? AND lease_until>?",
                self._fence(delivery),
            ).fetchone():
                raise LeaseLost()
            connection.execute(
                "UPDATE telegram_outbox SET next_part=next_part+1,attempts=0 WHERE update_id=?",
                (delivery.update_id,),
            )
            connection.execute(
                "UPDATE telegram_updates SET state='pending',lease_owner=NULL,lease_until=NULL "
                "WHERE update_id=?",
                (delivery.update_id,),
            )

    def purge_payloads(self, limit: int = 100) -> int:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid cleanup limit.")
        cutoff = utc_text(self.database.clock() - timedelta(hours=24))
        with self.database.connect() as connection, transaction(connection):
            rows = connection.execute(
                "SELECT update_id FROM telegram_updates WHERE terminal_at<=? "
                "AND payload_purged=0 ORDER BY terminal_at,update_id LIMIT ?",
                (cutoff, limit),
            ).fetchall()
            for row in rows:
                connection.execute("DELETE FROM telegram_outbox WHERE update_id=?", (row[0],))
                connection.execute(
                    "UPDATE telegram_updates SET chat_id=NULL,sender_id=NULL,subject=NULL,"
                    "question=NULL,traceparent=NULL,payload_purged=1 WHERE update_id=?",
                    (row[0],),
                )
            return len(rows)


class SendFailure(Exception):
    def __init__(self, *, transient: bool, retry_after: int = 1) -> None:
        self.transient = transient
        self.retry_after = retry_after
        super().__init__("Telegram request failed.")


class _TokenFilter(logging.Filter):
    def __init__(self, token: str) -> None:
        super().__init__()
        self._token = token

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if self._token in message:
            record.msg = message.replace(self._token, "[REDACTED]")
            record.args = ()
            record.exc_info = None
            record.exc_text = None
        return True


class TelegramHTTP:
    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self.transport = transport

    async def call(
        self,
        method: Literal["sendMessage", "setWebhook", "deleteWebhook"],
        payload: dict[str, object],
    ) -> None:
        token = self.settings.telegram_bot_token.get_secret_value()
        if not re.fullmatch(TELEGRAM_TOKEN_PATTERN, token):
            raise SendFailure(transient=False)
        scrub = _TokenFilter(token)
        loggers = [
            logging.getLogger(name)
            for name in (
                "httpx",
                "httpcore.connection",
                "httpcore.http11",
                "httpcore.http2",
                "httpcore.proxy",
                "httpcore.http_proxy",
                "httpcore.socks_proxy",
            )
        ]
        for logger in loggers:
            logger.addFilter(scrub)
        try:
            async with (
                asyncio.timeout(10),
                httpx.AsyncClient(
                    transport=self.transport, timeout=8, follow_redirects=False, trust_env=False
                ) as client,
            ):
                async with client.stream(
                    "POST", f"https://api.telegram.org/bot{token}/{method}", json=payload
                ) as response:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > RESPONSE_MAX_BYTES:
                            raise SendFailure(transient=True)
                        body.extend(chunk)
                    try:
                        raw: object = json.loads(body)
                        value = _object(raw)
                    except (ValueError, DomainError):
                        raise SendFailure(transient=True) from None
                    code = value.get("error_code", response.status_code)
                    if response.status_code == 429 or code == 429:
                        parameters = value.get("parameters")
                        delay: object = (
                            _object(parameters).get("retry_after")
                            if isinstance(parameters, dict)
                            else None
                        )
                        if type(delay) is not int or delay < 0:
                            header = response.headers.get("retry-after", "1")
                            delay = int(header) if re.fullmatch(r"[0-9]{1,9}", header) else 1
                        raise SendFailure(transient=True, retry_after=max(1, delay))
                    if response.status_code >= 500 or type(code) is int and code >= 500:
                        raise SendFailure(transient=True)
                    if not 200 <= response.status_code < 300 or value.get("ok") is not True:
                        raise SendFailure(transient=False)
                    if method == "sendMessage":
                        result = value.get("result")
                        if (
                            not isinstance(result, dict)
                            or type(_object(result).get("message_id")) is not int
                        ):
                            raise SendFailure(transient=True)
                    elif value.get("result") is not True:
                        raise SendFailure(transient=False)
        except (httpx.HTTPError, TimeoutError):
            raise SendFailure(transient=True) from None
        finally:
            for logger in loggers:
                logger.removeFilter(scrub)

    async def send(self, chat_id: int, text: str) -> None:
        await self.call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text,
                "link_preview_options": {"is_disabled": True},
                "protect_content": True,
                "allow_paid_broadcast": False,
            },
        )


class TelegramDispatcher:
    def __init__(
        self,
        services: ApiServices,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        background: bool = True,
        drain_timeout: float = 2,
    ) -> None:
        self.services = services
        self.store = TelegramStore(services.database)
        self.http = TelegramHTTP(services.settings, transport=transport)
        self.channel = verify_telegram_channel(
            (services.settings.telegram_webhook_secret.get_secret_value(),),
            settings=services.settings,
        )
        self.background = background
        self.drain_timeout = drain_timeout
        self.task: asyncio.Task[None] | None = None
        self.wakeup = asyncio.Event()
        self.closing = False

    async def start(self) -> None:
        if self.closing or self.task is not None:
            raise ServiceUnavailable()
        if self.background:
            self.task = asyncio.create_task(self._run(), name="telegram.dispatcher")

    async def close(self) -> None:
        self.closing = True
        self.wakeup.set()
        if self.task is not None:
            _, pending = await asyncio.wait({self.task}, timeout=self.drain_timeout)
            if pending:
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _run(self) -> None:
        failed = False
        while not self.closing:
            self.wakeup.clear()
            try:
                if await self.process_one():
                    failed = False
                    continue
            except Exception:
                if not failed:
                    logging.getLogger("unipulse.telegram").warning(
                        "Telegram dispatcher unavailable."
                    )
                failed = True
            try:
                await asyncio.wait_for(self.wakeup.wait(), timeout=1)
            except TimeoutError:
                pass

    async def process_one(self) -> bool:
        delivery = await self.services.run(self.store.claim)
        if delivery is None:
            return False
        parent = parse_traceparent(delivery.traceparent)
        try:
            async with self.services.telemetry.astart_span(
                "telegram.delivery",
                "internal",
                parent=parent or ParentPolicy.ROOT,
                attributes={"component": "telegram"},
            ):
                await self._deliver(delivery)
        except LeaseLost:
            return True
        except BaseException:
            try:
                await self.services.run(partial(self.store.release, delivery))
            except Exception:
                logging.getLogger("unipulse.telegram").warning("Lease recovery deferred to expiry.")
            raise
        return True

    async def _deliver(self, delivery: Delivery) -> None:
        if utc_text(self.services.database.clock()) >= delivery.deadline:
            await self.services.run(partial(self.store.finish, delivery, "deadline"))
            return
        parts = delivery.parts
        generation = delivery.corpus_generation
        if parts is None:
            if delivery.generation_attempts >= 3:
                parts = split_text(UNAVAILABLE)
            else:
                await self.services.run(partial(self.store.generation_started, delivery))
                now = self.services.database.clock()
                principal = telegram_principal(
                    self.channel, delivery.sender_id, settings=self.services.settings, now=now
                )
                await self.services.run(
                    partial(self.services.sessions.create, principal, issued_at=now)
                )
                try:
                    async with asyncio.timeout(min(25, self._remaining(delivery))):
                        answer = await self.services.answers.answer_question(
                            delivery.question, principal
                        )
                    parts = split_text(answer.text)
                    generation = answer.corpus_generation
                except Exception:
                    logging.getLogger("unipulse.telegram").warning("Telegram answer unavailable.")
                    parts = split_text(UNAVAILABLE)
                finally:
                    await self.services.run(partial(self.services.sessions.revoke, principal))
            await self.services.run(
                partial(self.store.save_parts, delivery, parts, corpus_generation=generation)
            )
        if self._remaining(delivery) <= 0:
            await self.services.run(partial(self.store.finish, delivery, "deadline"))
            return
        try:
            admitted = await self.services.run(
                partial(self.store.sending, delivery, corpus_generation=generation)
            )
        except CorpusChanged:
            if delivery.next_part:
                await self.services.run(partial(self.store.finish, delivery, "generation_failed"))
            else:
                await self.services.run(partial(self.store.invalidate_parts, delivery))
            return
        if not admitted:
            await self.services.run(partial(self.store.finish, delivery, "send_failed"))
            return
        if self._remaining(delivery) <= 0:
            await self.services.run(partial(self.store.finish, delivery, "deadline"))
            return
        try:
            try:
                async with asyncio.timeout(min(10, self._remaining(delivery))):
                    await self.http.send(delivery.chat_id, parts[delivery.next_part])
            except TimeoutError:
                raise SendFailure(transient=True) from None
        except SendFailure as error:
            if error.transient and error.retry_after >= DELIVERY_SECONDS:
                await self.services.run(partial(self.store.finish, delivery, "deadline"))
                return
            next_at = utc_text(
                self.services.database.clock() + timedelta(seconds=error.retry_after)
            )
            if not error.transient or delivery.attempts + 1 >= 3:
                await self.services.run(partial(self.store.finish, delivery, "send_failed"))
            elif next_at >= delivery.deadline:
                await self.services.run(partial(self.store.finish, delivery, "deadline"))
            else:
                await self.services.run(
                    partial(self.store.release, delivery, delay=error.retry_after)
                )
            return
        await self.services.run(partial(self.store.advance, delivery, len(parts)))

    def _remaining(self, delivery: Delivery) -> float:
        return max(
            0,
            (
                datetime.fromisoformat(delivery.deadline) - self.services.database.clock()
            ).total_seconds(),
        )


class TelegramSecretMiddleware:
    def __init__(self, app: ASGIApp, *, settings: Settings, error_handler: ErrorHandler) -> None:
        self.app, self.settings, self.error_handler = app, settings, error_handler

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["path"] != "/webhooks/telegram"
            or scope["method"] != "POST"
        ):
            await self.app(scope, receive, send)
            return
        state: dict[str, object] = scope.setdefault("state", {})
        values = tuple(
            value.decode("latin1")
            for key, value in scope["headers"]
            if key.lower() == SECRET_HEADER
        )
        request = Request(scope)
        services: object = getattr(request.app.state, "services", None)
        try:
            state["telegram_channel"] = verify_telegram_channel(values, settings=self.settings)
            if not isinstance(services, ApiServices) or (
                services.startup_failed or services.closed or services.closing
            ):
                raise ServiceUnavailable()
        except (DomainError, ServiceUnavailable) as error:
            if isinstance(services, ApiServices):
                parents = [
                    value.decode("latin1")
                    for key, value in scope["headers"]
                    if key.lower() == b"traceparent"
                ]
                parent = services.telemetry.resolve_parent(
                    parents[0] if len(parents) == 1 else None
                )
                async with services.telemetry.astart_span(
                    "http.request",
                    "server",
                    parent=parent or ParentPolicy.ROOT,
                    attributes={"component": "telegram"},
                ) as span:
                    state["trace_id"] = span.trace_id
                    response = await self.error_handler(request, error)
                    response.headers["traceparent"] = span.traceparent
                    await response(scope, receive, send)
            else:
                context = SpanContext(trace_id=uuid4().hex, span_id=uuid4().hex[:16])
                state["trace_id"] = context.trace_id
                response = await self.error_handler(request, error)
                response.headers["traceparent"] = context.traceparent
                await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class WebhookAccepted(BaseModel):
    ok: Literal[True] = True


def telegram_openapi(schema: dict[str, object]) -> None:
    components = _object(schema["components"])
    schemes = _object(components.setdefault("securitySchemes", {}))
    schemes["TelegramWebhookSecret"] = {
        "type": "apiKey",
        "in": "header",
        "name": SECRET_HEADER.decode(),
        "description": (
            "Configured webhook secret; validated before body reading. "
            "Disabled without Telegram configuration."
        ),
    }
    components["securitySchemes"] = schemes
    schema["components"] = components
    paths = _object(schema["paths"])
    path = _object(paths["/webhooks/telegram"])
    operation = _object(path["post"])
    operation["security"] = [{"TelegramWebhookSecret": []}]
    operation["description"] = (
        "Telegram Bot API Update, secret-first. Private human text only; known other update kinds "
        "acknowledge and ignore. Durable acceptance before200; 501-character questions enqueue a "
        "bounded rejection reply. No bearer principal or role override. Durable retry attempts "
        "may duplicate sends; acceptance does not guarantee delivery."
    )
    operation["requestBody"] = {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["update_id"],
                    "properties": {
                        "update_id": {"type": "integer", "minimum": 0, "maximum": 2**52 - 1}
                    },
                    "oneOf": [
                        {"required": [kind], "properties": {kind: {"type": "object"}}}
                        for kind in sorted(IGNORED_FIELDS | {"message"})
                    ],
                    "description": (
                        "Official Update envelope. message must contain chat/from identity and "
                        "optional text; private IDs must agree. Other fields are ignored."
                    ),
                }
            }
        },
    }
    path["post"] = operation
    paths["/webhooks/telegram"] = path
    schema["paths"] = paths


@router.post(
    "/webhooks/telegram",
    response_model=WebhookAccepted,
    responses={
        403: {"description": "Invalid webhook secret", "model": ApiErrorResponse},
        422: {"description": "Malformed update", "model": ApiErrorResponse},
        429: {"description": "Sender or IP rate limit", "model": ApiErrorResponse},
        503: {"description": "Disabled, unavailable or full", "model": ApiErrorResponse},
    },
)
async def webhook(request: Request, services: Services) -> WebhookAccepted:
    channel: object = getattr(request.state, "telegram_channel", None)
    dispatcher: object = getattr(request.app.state, "telegram", None)
    if not isinstance(channel, VerifiedTelegramChannel) or not isinstance(
        dispatcher, TelegramDispatcher
    ):
        raise ServiceUnavailable()
    incoming = parse_update(await request.body())
    subject: str | None = None
    if incoming.sender_id is not None:
        principal = telegram_principal(
            channel, incoming.sender_id, settings=services.settings, now=services.database.clock()
        )
        subject = str(principal.subject)
        await services.admit_telegram(request, verified_sender=subject, principal=principal)
    else:
        admission: object = getattr(request.state, "deferred_admission", None)
        if (
            not isinstance(admission, DeferredAdmission)
            or admission.limiter is not services.limiter
        ):
            raise ServiceUnavailable()
        decision = await services.run(admission.fallback)
        if not decision.allowed:
            raise RateLimitExceeded(decision.retry_after)
    try:
        await services.run(
            partial(dispatcher.store.accept, incoming, subject, services.telemetry.traceparent)
        )
    except QueueFull:
        raise ServiceUnavailable() from None
    dispatcher.wakeup.set()
    return WebhookAccepted()
