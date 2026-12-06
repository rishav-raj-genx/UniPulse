import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

import httpx
import pytest
from pydantic import SecretStr
from test_search import chunk

from unipulse.config import Settings
from unipulse.db import Database
from unipulse.rag.contracts import GenerationRequest, GenerationResult, ProviderName, Scope
from unipulse.rag.providers import (
    FreeTierEvidence,
    GeminiAdapter,
    GroqAdapter,
    ProviderChain,
    ProviderCode,
    ProviderError,
)
from unipulse.repositories import SpanRepository
from unipulse.telemetry import Telemetry, parse_traceparent

CANARY = "CANARY-private-key-prompt-provider-exception"
TEST_MODEL = "unit-test-generation-model"


@pytest.fixture
def live_settings(jwt_secret: SecretStr) -> Settings:
    return Settings(
        app_env="test",
        jwt_secret=jwt_secret,
        llm_mode="live",
        allow_remote_ai=True,
        free_tier_confirmed=True,
        gemini_api_key=SecretStr(CANARY),
        groq_api_key=SecretStr(CANARY),
        gemini_chat_model=TEST_MODEL,
    )


def attestation(
    provider: ProviderName,
    model: str,
    now: datetime,
    *,
    operation: Literal["generateContent", "embedContent"] = "generateContent",
    dimensions: tuple[int, ...] = (),
) -> FreeTierEvidence:
    return FreeTierEvidence(
        provider=provider,
        model=model,
        operations=(operation,),
        dimensions=dimensions,
        account_hash="a" * 64,
        source_url="https://example.invalid/test-only-account-audit",
        verified_at=now - timedelta(seconds=1),
        expires_at=now + timedelta(hours=1),
        free_eligible=True,
        billing_disabled=True,
    )


def request() -> GenerationRequest:
    return GenerationRequest(
        question=CANARY,
        scope=Scope(role="student", branch="CSE_AIML", semester=3),
        chunks=(chunk(text="Synthetic: " + CANARY),),
    )


class Wire:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, object], str | None]] = []
        self.failures: dict[str, list[int | str]] = {"gemini": [], "groq": []}
        self.actions = ["generateContent"]
        self.groq_model = "llama-3.3-70b-versatile"
        self.gemini_version: str | None = None
        self.waiting = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.on_generate: Callable[[], None] | None = None

    async def send(self, req: httpx.Request) -> httpx.Response:
        provider = "gemini" if req.url.host == "generativelanguage.googleapis.com" else "groq"
        payload: dict[str, object] = json.loads(req.content) if req.content else {}
        self.calls.append((provider, req.url.path, payload, req.headers.get("traceparent")))
        if req.method == "GET":
            if provider == "gemini":
                return httpx.Response(
                    200,
                    json={
                        "models": [
                            {
                                "name": "models/" + TEST_MODEL,
                                "version": "test-revision",
                                "supportedGenerationMethods": self.actions,
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [
                        {
                            "id": self.groq_model,
                            "created": 1,
                            "object": "model",
                            "owned_by": "test",
                            "active": True,
                            "context_window": 131072,
                        }
                    ],
                },
            )
        if self.on_generate:
            self.on_generate()
        failure = self.failures[provider].pop(0) if self.failures[provider] else 200
        if failure == "wait":
            self.waiting.set()
            try:
                await asyncio.Event().wait()
            finally:
                self.cancelled.set()
        if failure == "timeout":
            raise httpx.ReadTimeout(CANARY, request=req)
        if isinstance(failure, int) and failure != 200:
            return httpx.Response(
                failure, json={"error": {"code": failure, "message": CANARY, "type": "test"}}
            )
        if provider == "gemini":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [{"text": "Synthetic result. [DOC_A:p.1]"}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 3},
                    "modelVersion": self.gemini_version,
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": self.groq_model,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Synthetic result. [DOC_A:p.1]",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 4, "completion_tokens": 5, "total_tokens": 9},
            },
        )


async def adapters(
    settings: Settings, now: datetime, wire: Wire
) -> tuple[GeminiAdapter, GroqAdapter]:
    transport = httpx.MockTransport(wire.send)
    gemini = GeminiAdapter(
        settings,
        evidence=attestation("gemini", TEST_MODEL, now),
        transport=transport,
        clock=lambda: now,
    )
    groq = GroqAdapter(
        settings,
        evidence=attestation("groq", settings.groq_chat_model, now),
        transport=transport,
        clock=lambda: now,
    )
    await gemini.check_capability()
    await groq.check_capability()
    wire.calls.clear()
    return gemini, groq


@pytest.mark.asyncio
async def test_actual_sdk_success_and_usage(live_settings: Settings, now: datetime) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    result = await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(request())
    assert result.candidate is not None and result.candidate.provider == "gemini"
    assert (result.candidate.input_tokens, result.candidate.output_tokens) == (2, 3)
    assert [c[0] for c in wire.calls] == ["gemini"]
    payload = wire.calls[0][2]
    assert payload["generationConfig"]["maxOutputTokens"] == 1024
    assert "tools" not in payload


@pytest.mark.parametrize("failure", [429, 503, "timeout"])
@pytest.mark.asyncio
async def test_exact_failover_attempts(
    live_settings: Settings, now: datetime, failure: int | str
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = [failure]
    result = await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(request())
    assert result.candidate is not None and result.candidate.provider == "groq"
    assert result.candidate.model == "llama-3.3-70b-versatile"
    assert [c[0] for c in wire.calls] == ["gemini", "groq"]


@pytest.mark.parametrize("failure", [400, 401, 403, 404, 422])
@pytest.mark.asyncio
async def test_configuration_error_never_retries_or_falls_back(
    live_settings: Settings, now: datetime, failure: int
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = [failure]
    result = await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(request())
    assert result.candidate is None and result.degraded_reason == ProviderCode.CONFIGURATION
    assert [c[0] for c in wire.calls] == ["gemini"] and CANARY not in result.model_dump_json()


@pytest.mark.asyncio
async def test_all_transient_failures_and_circuit_exact_boundary(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures = {"gemini": [503], "groq": [429]}
    clock: list[float] = [0.0]
    chain = ProviderChain(live_settings, gemini=gemini, groq=groq, clock=lambda: clock[0])
    first = await chain.generate(request())
    assert first.candidate is None
    assert [c[0] for c in wire.calls] == ["gemini", "groq"]
    clock[0] = 59.999
    assert (await chain.generate(request())).degraded_reason == ProviderCode.CIRCUIT_OPEN
    assert len(wire.calls) == 2
    clock[0] = 60
    assert (await chain.generate(request())).candidate is not None
    assert len(wire.calls) == 3


@pytest.mark.asyncio
async def test_model_listing_is_not_free_evidence(live_settings: Settings, now: datetime) -> None:
    wire = Wire()
    adapter = GeminiAdapter(
        live_settings, transport=httpx.MockTransport(wire.send), clock=lambda: now
    )
    await adapter.check_capability()
    with pytest.raises(ProviderError) as caught:
        await adapter.generate(request())
    assert caught.value.code == ProviderCode.ELIGIBILITY
    assert len(wire.calls) == 1 and wire.calls[0][1].endswith("/models")


@pytest.mark.asyncio
async def test_no_capability_check_means_no_generation(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    adapter = GeminiAdapter(
        live_settings,
        evidence=attestation("gemini", TEST_MODEL, now),
        transport=httpx.MockTransport(wire.send),
        clock=lambda: now,
    )
    with pytest.raises(ProviderError) as caught:
        await adapter.generate(request())
    assert caught.value.code == ProviderCode.CAPABILITY and wire.calls == []


@pytest.mark.parametrize(
    "change",
    [
        "missing_model",
        "missing_operation",
        "expired_evidence",
        "wrong_model",
        "wrong_account_provider",
    ],
)
@pytest.mark.asyncio
async def test_capability_and_eligibility_fail_closed(
    live_settings: Settings, now: datetime, change: str
) -> None:
    wire = Wire()
    evidence = attestation("gemini", TEST_MODEL, now)
    if change == "missing_model":
        live_settings = live_settings.model_copy(update={"gemini_chat_model": "absent-test-model"})
    elif change == "missing_operation":
        wire.actions = ["countTokens"]
    elif change == "expired_evidence":
        evidence = attestation("gemini", TEST_MODEL, now - timedelta(hours=2))
    elif change == "wrong_model":
        evidence = attestation("gemini", "other-unit-model", now)
    else:
        evidence = attestation("groq", TEST_MODEL, now)
    adapter = GeminiAdapter(
        live_settings,
        evidence=evidence,
        transport=httpx.MockTransport(wire.send),
        clock=lambda: now,
    )
    if change.startswith("missing"):
        with pytest.raises(ProviderError):
            await adapter.check_capability()
    else:
        await adapter.check_capability()
        with pytest.raises(ProviderError) as caught:
            await adapter.generate(request())
        assert caught.value.code == ProviderCode.ELIGIBILITY
    assert len(wire.calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"gemini_chat_model": ""},
        {"gemini_api_key": SecretStr("")},
        {"free_tier_confirmed": False},
        {"allow_remote_ai": False},
    ],
)
@pytest.mark.asyncio
async def test_disabled_gemini_never_opens_transport(
    live_settings: Settings, change: dict[str, object]
) -> None:
    settings = live_settings.model_copy(update=change)
    wire = Wire()
    adapter = GeminiAdapter(settings, transport=httpx.MockTransport(wire.send))
    assert not adapter.enabled
    with pytest.raises(ProviderError):
        await adapter.list_models()
    assert wire.calls == []


@pytest.mark.asyncio
async def test_blank_gemini_can_use_verified_groq(live_settings: Settings, now: datetime) -> None:
    settings = live_settings.model_copy(update={"gemini_chat_model": ""})
    wire = Wire()
    gemini = GeminiAdapter(settings, transport=httpx.MockTransport(wire.send))
    groq = GroqAdapter(
        settings,
        evidence=attestation("groq", settings.groq_chat_model, now),
        transport=httpx.MockTransport(wire.send),
        clock=lambda: now,
    )
    await groq.check_capability()
    wire.calls.clear()
    outcome = await ProviderChain(settings, gemini=gemini, groq=groq).generate(request())
    assert outcome.candidate is not None and outcome.candidate.provider == "groq"
    assert [c[0] for c in wire.calls] == ["groq"]


@pytest.mark.asyncio
async def test_groq_unavailable_does_not_substitute_model(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    wire.groq_model = "different-model"
    adapter = GroqAdapter(
        live_settings,
        evidence=attestation("groq", live_settings.groq_chat_model, now),
        transport=httpx.MockTransport(wire.send),
        clock=lambda: now,
    )
    with pytest.raises(ProviderError):
        await adapter.check_capability()
    assert len(wire.calls) == 1


@pytest.mark.asyncio
async def test_empty_evidence_and_policy_off_no_calls(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    chain = ProviderChain(live_settings, gemini=gemini, groq=groq)
    assert (await chain.generate(request().model_copy(update={"chunks": ()}))).candidate is None
    chain.settings = live_settings.model_copy(update={"free_tier_confirmed": False})
    assert (await chain.generate(request())).degraded_reason == ProviderCode.DISABLED
    assert wire.calls == []


@pytest.mark.asyncio
async def test_cancellation_resets_trace_and_does_not_fallback(
    live_settings: Settings, now: datetime, database: Database
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = ["wait"]
    telemetry = Telemetry(database, backend="local")
    chain = ProviderChain(live_settings, gemini=gemini, groq=groq, telemetry=telemetry)
    task = asyncio.create_task(chain.generate(request()))
    await asyncio.wait_for(wire.waiting.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert wire.cancelled.is_set() and [c[0] for c in wire.calls] == ["gemini"]
    assert telemetry.current is None and chain._open_until == {}


@pytest.mark.asyncio
async def test_trace_usage_sanitized_without_payloads(
    live_settings: Settings, now: datetime, database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = [503]
    telemetry = Telemetry(database, backend="local")
    with telemetry.start_span("rag.request") as root:
        result = await ProviderChain(
            live_settings, gemini=gemini, groq=groq, telemetry=telemetry
        ).generate(request())
    records = SpanRepository(database, context="local-telemetry").trace(root.trace_id)
    text = "".join(r.model_dump_json() for r in records) + caplog.text
    assert CANARY not in text and result.candidate is not None
    assert len(records) == 3 and all(parse_traceparent(c[3]) is not None for c in wire.calls)
    successful = next(r for r in records if r.name == "rag.groq.generate")
    assert (
        successful.attributes["input_tokens"] == 4 and successful.attributes["output_tokens"] == 5
    )


@pytest.mark.asyncio
async def test_real_async_timeout_cancels_request_then_fails_over(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = ["wait"]
    result = await ProviderChain(
        live_settings, gemini=gemini, groq=groq, attempt_seconds=0.05, total_seconds=0.2
    ).generate(request())
    assert (
        result.candidate is not None
        and result.candidate.provider == "groq"
        and wire.cancelled.is_set()
    )
    assert [c[0] for c in wire.calls] == ["gemini", "groq"]


@dataclass
class StubProvider:
    name: ProviderName
    action: Callable[[], GenerationResult]
    calls: int = 0
    enabled: bool = True

    async def generate(
        self, req: GenerationRequest, *, traceparent: str | None = None
    ) -> GenerationResult:
        self.calls += 1
        return self.action()


@pytest.mark.parametrize(
    "elapsed,code,expected",
    [
        (7.999, ProviderCode.CONFIGURATION, ProviderCode.CONFIGURATION),
        (8.0, ProviderCode.CONFIGURATION, None),
        (18.0, ProviderCode.CONFIGURATION, ProviderCode.TIMEOUT),
    ],
)
@pytest.mark.asyncio
async def test_error_before_after_attempt_deadline(
    live_settings: Settings, elapsed: float, code: ProviderCode, expected: ProviderCode | None
) -> None:
    clock: list[float] = [0]

    def late() -> GenerationResult:
        clock[0] += elapsed
        raise ProviderError(code)

    good = GenerationResult(text="Synthetic result.", provider="groq", model="unit-test")
    first = StubProvider("gemini", late)
    second = StubProvider("groq", lambda: good)
    result = await ProviderChain(
        live_settings, gemini=first, groq=second, clock=lambda: clock[0]
    ).generate(request())
    if expected is None:
        assert result.candidate == good
    else:
        assert result.candidate is None and result.degraded_reason == expected
    assert first.calls == 1 and second.calls == int(expected is None)


@pytest.mark.asyncio
async def test_groq_listing_alone_does_not_prove_free(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    adapter = GroqAdapter(
        live_settings, transport=httpx.MockTransport(wire.send), clock=lambda: now
    )
    await adapter.check_capability()
    with pytest.raises(ProviderError) as caught:
        await adapter.generate(request())
    assert caught.value.code == ProviderCode.ELIGIBILITY and len(wire.calls) == 1


@pytest.mark.asyncio
async def test_transient_failover_remains_degraded(live_settings: Settings, now: datetime) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = [503]
    chain = ProviderChain(live_settings, gemini=gemini, groq=groq)
    first = await chain.generate(request())
    second = await chain.generate(request())
    assert first.candidate is not None and first.degraded_reason == ProviderCode.SERVICE_UNAVAILABLE
    assert second.candidate is not None and second.degraded_reason == ProviderCode.CIRCUIT_OPEN
    assert [c[0] for c in wire.calls] == ["gemini", "groq", "groq"]


@pytest.mark.asyncio
async def test_absent_credentials_make_no_sdk_requests(live_settings: Settings) -> None:
    settings = live_settings.model_copy(
        update={"gemini_api_key": SecretStr(""), "groq_api_key": SecretStr("")}
    )
    wire = Wire()
    transport = httpx.MockTransport(wire.send)
    result = await ProviderChain(
        settings,
        gemini=GeminiAdapter(settings, transport=transport),
        groq=GroqAdapter(settings, transport=transport),
    ).generate(request())
    assert result.candidate is None and wire.calls == []


@pytest.mark.asyncio
async def test_cross_role_payload_never_reaches_provider(
    live_settings: Settings, now: datetime
) -> None:
    from pydantic import ValidationError

    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    forged = request().model_copy(update={"chunks": (chunk(allowed_roles=["faculty"]),)})
    with pytest.raises(ValidationError):
        await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(forged)
    assert wire.calls == []


@pytest.mark.asyncio
async def test_unsafe_false_billing_attestation_rejected(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    invalid = attestation("gemini", TEST_MODEL, now).model_copy(update={"billing_disabled": False})
    adapter = GeminiAdapter(
        live_settings, evidence=invalid, transport=httpx.MockTransport(wire.send), clock=lambda: now
    )
    await adapter.check_capability()
    with pytest.raises(ProviderError) as caught:
        await adapter.generate(request())
    assert caught.value.code == ProviderCode.ELIGIBILITY and len(wire.calls) == 1


@pytest.mark.parametrize(
    "dimension,values",
    [(2, [1.0, 0.0]), (3, [1.0, 0.0]), (2, [0.0, 0.0]), (2, [float("nan"), 1.0])],
)
@pytest.mark.asyncio
async def test_remote_embedding_sdk_dimension_and_space(
    live_settings: Settings, now: datetime, dimension: int, values: list[float]
) -> None:
    from unipulse.rag.embeddings import GeminiEmbeddings

    model = "unit-test-embedding-model"
    settings = live_settings.model_copy(
        update={"embedding_provider": "gemini", "gemini_embedding_model": model}
    )
    calls: list[dict[str, object]] = []

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/" + model,
                            "version": "test-revision",
                            "supportedGenerationMethods": ["embedContent"],
                        }
                    ]
                },
            )
        payload: dict[str, object] = json.loads(req.content)
        calls.append(payload)
        if "batchEmbedContents" in req.url.path:
            requests = payload.get("requests")
            assert isinstance(requests, list)
            return httpx.Response(200, json={"embeddings": [{"values": values} for _ in requests]})
        return httpx.Response(200, json={"embedding": {"values": values}})

    adapter = GeminiAdapter(
        settings,
        operation="embedContent",
        evidence=attestation(
            "gemini", model, now, operation="embedContent", dimensions=(dimension,)
        ),
        transport=httpx.MockTransport(handler),
        clock=lambda: now,
    )
    await adapter.check_capability()
    provider = GeminiEmbeddings(adapter, dimension=dimension)
    if dimension == 2 and values == [1.0, 0.0]:
        assert await provider.embed_documents(["synthetic one", "synthetic two"]) == (
            (1.0, 0.0),
            (1.0, 0.0),
        )
        assert await provider.embed_query("synthetic query") == (1.0, 0.0)
        assert len(provider.fingerprint) == 64 and provider.fingerprint != "a" * 64
    else:
        with pytest.raises((ValueError, ProviderError)):
            await provider.embed_documents(["synthetic"])
    assert calls


@pytest.mark.asyncio
async def test_sdk_reported_model_version_is_preserved(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.gemini_version = "unit-test-resolved-version"
    result = await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(request())
    assert result.candidate is not None and result.candidate.model == "unit-test-resolved-version"


@pytest.mark.asyncio
async def test_unexpected_groq_model_is_configuration_failure(
    live_settings: Settings, now: datetime
) -> None:
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = [503]
    wire.groq_model = "unexpected-model"
    result = await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(request())
    assert result.candidate is None and result.degraded_reason == ProviderCode.CONFIGURATION


@pytest.mark.asyncio
async def test_unrelated_sdk_environment_cannot_redirect_provider_keys(
    live_settings: Settings, now: datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://untrusted.invalid")
    monkeypatch.setenv("GROQ_BASE_URL", "https://untrusted.invalid")
    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    wire.failures["gemini"] = [503]
    result = await ProviderChain(live_settings, gemini=gemini, groq=groq).generate(request())
    assert result.candidate is not None and [c[0] for c in wire.calls] == ["gemini", "groq"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["gemini", "groq"])
async def test_chat_protocol_discovers_and_checks_capabilities(
    live_settings: Settings, now: datetime, name: ProviderName
) -> None:
    from unipulse.rag.contracts import ChatProvider, ModelCapability

    wire = Wire()
    gemini, groq = await adapters(live_settings, now, wire)
    provider: ChatProvider = gemini if name == "gemini" else groq
    catalog: tuple[ModelCapability, ...] = await provider.list_models()
    verified: ModelCapability = await provider.check_capability()
    assert verified in catalog and verified.provider == name
    assert "generateContent" in verified.operations
    assert [call[0] for call in wire.calls] == [name, name]
