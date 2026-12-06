import secrets
import socket
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr, TypeAdapter, ValidationError

from unipulse import (
    ConfigurationError,
    CourseId,
    DomainError,
    ErrorCode,
    FiniteDecimal,
    FiniteFloat,
    Principal,
    Settings,
    StrictInteger,
)


def test_defaults(jwt_secret: SecretStr) -> None:
    settings = Settings(jwt_secret=jwt_secret)
    assert settings.app_env == "development"
    assert settings.database_path == Path("var/unipulse.sqlite3")
    assert settings.llm_mode == "extractive"
    assert settings.search_backend == "local"
    assert not settings.allow_remote_ai
    assert not settings.cr_login_enabled
    assert not settings.faculty_login_enabled
    assert settings.gemini_chat_model == settings.gemini_embedding_model == ""


def test_missing_secret() -> None:
    with pytest.raises(ConfigurationError, match="Invalid application configuration"):
        Settings()


@pytest.mark.parametrize(
    "secret", ["", "short", "x" * 64, "example-" * 8, "change-me-" * 8, "0123456789abcdef" * 2]
)
def test_weak_secret(secret: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        Settings(jwt_secret=secret)
    assert str(caught.value) == "Invalid application configuration."


@pytest.mark.parametrize("field", ["cors_origins", "allowed_hosts", "trusted_proxy_cidrs"])
@pytest.mark.parametrize("value", ["not-json", '{"key":"value"}', "[1]", "null"])
def test_bad_env_lists(
    monkeypatch: pytest.MonkeyPatch, jwt_secret: SecretStr, field: str, value: str
) -> None:
    monkeypatch.setenv(field.upper(), value)
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret)


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.example.org",
        "null",
        "https://user:token@example.org",
        "https://example.org/path",
    ],
)
def test_bad_origins(jwt_secret: SecretStr, origin: str) -> None:
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, cors_origins=[origin])


@pytest.mark.parametrize(
    "key,value",
    [
        ("app_env", "staging"),
        ("search_backend", "remote"),
        ("llm_mode", "magic"),
        ("embedding_provider", "cloud"),
        ("telemetry_backend", "other"),
        ("azure_search_semantic", "paid"),
        ("unknown_key", "payload"),
    ],
)
def test_invalid_settings(jwt_secret: SecretStr, key: str, value: object) -> None:
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, **{key: value})


def production(secret: SecretStr) -> dict[str, object]:
    return {
        "jwt_secret": secret,
        "app_env": "production",
        "database_path": "/data/app.sqlite3",
        "document_root": "/data/documents",
        "model_cache_dir": "/data/models",
        "allowed_hosts": ["api.example.org"],
        "cors_origins": ["https://app.example.org"],
        "public_api_url": "https://api.example.org",
        "public_web_url": "https://app.example.org",
        "vite_api_base_url": "https://api.example.org",
    }


def test_production(jwt_secret: SecretStr) -> None:
    settings = Settings(**production(jwt_secret))
    assert settings.app_env == "production"


@pytest.mark.parametrize(
    "key,value",
    [
        ("database_path", "./relative.sqlite3"),
        ("document_root", "/tmp/documents"),
        ("model_cache_dir", "/data/../tmp/models"),
        ("cors_origins", ["http://app.example.org"]),
        ("allowed_hosts", ["*"]),
        ("allowed_hosts", ["localhost"]),
        ("public_api_url", "http://api.example.org"),
        ("public_web_url", ""),
        ("vite_api_base_url", "https://127.0.0.1"),
    ],
)
def test_production_rejections(jwt_secret: SecretStr, key: str, value: object) -> None:
    values = production(jwt_secret)
    values[key] = value
    with pytest.raises(ConfigurationError):
        Settings(**values)


def test_secret_redaction(jwt_secret: SecretStr) -> None:
    settings = Settings(jwt_secret=jwt_secret, gemini_api_key=jwt_secret)
    for output in (
        repr(settings),
        str(settings),
        str(settings.model_dump()),
        settings.model_dump_json(),
    ):
        assert all(jwt_secret.get_secret_value() not in item for item in (output,))
    with pytest.raises(ConfigurationError) as caught:
        Settings(
            jwt_secret=jwt_secret,
            public_api_url=f"https://user:{jwt_secret.get_secret_value()}@example.org",
        )
    assert all(jwt_secret.get_secret_value() not in item for item in (repr(caught.value),))
    assert caught.value.__cause__ is None


def test_environment_precedence(monkeypatch: pytest.MonkeyPatch, jwt_secret: SecretStr) -> None:
    monkeypatch.setenv("JWT_SECRET", jwt_secret.get_secret_value())
    monkeypatch.setenv("APP_ENV", "test")
    assert Settings().app_env == "test"
    assert Settings(app_env="development").app_env == "development"


def test_dotenv_explicit_only(tmp_path: Path, jwt_secret: SecretStr) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"JWT_SECRET={jwt_secret.get_secret_value()}\nAPP_ENV=test\nDEPLOY_SSH_KEY=\n"
    )
    with pytest.raises(ConfigurationError):
        Settings()
    assert Settings.load(env_file).app_env == "test"
    with pytest.raises(ConfigurationError):
        Settings.load()
    env_file.write_text(f"JWT_SECRET={jwt_secret.get_secret_value()}\nTYPO_KEY=unexpected\n")
    with pytest.raises(ConfigurationError):
        Settings.load(env_file)


def test_roles_disabled_and_plaintext_rejected(jwt_secret: SecretStr) -> None:
    assert not Settings(jwt_secret=jwt_secret, cr_passcode_hash="").cr_login_enabled
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, cr_passcode_hash=secrets.token_urlsafe(32))


@pytest.mark.parametrize(
    "values",
    [
        {"llm_mode": "live"},
        {"embedding_provider": "gemini"},
        {"search_backend": "azure"},
        {"telegram_bot_token": "invalid"},
        {"telegram_webhook_secret": "short"},
        {"trusted_proxy_cidrs": ["0.0.0.0/0"]},
        {"trusted_proxy_cidrs": ["bad"]},
    ],
)
def test_optional_channels_fail_closed(jwt_secret: SecretStr, values: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, **values)


def principal_values() -> dict[str, object]:
    return {
        "subject": uuid4(),
        "role": "student",
        "branch": "CSE_AIML",
        "semester": 3,
        "jti": uuid4(),
        "expires_at": datetime.now(UTC),
    }


def test_principal() -> None:
    principal = Principal.model_validate(principal_values())
    assert principal.semester == 3
    with pytest.raises(ValidationError):
        principal.role = "faculty"


@pytest.mark.parametrize(
    "key,value",
    [
        ("role", "admin"),
        ("branch", "CSE"),
        ("semester", 0),
        ("semester", 9),
        ("semester", True),
        ("semester", 3.0),
        ("semester", "3"),
        ("subject", "not-a-uuid"),
        ("jti", "not-a-uuid"),
        ("owner", "injected"),
        ("expires_at", datetime(2026, 1, 1)),
    ],
)
def test_principal_rejects_invalid_values(key: str, value: object) -> None:
    values = principal_values()
    values[key] = value
    with pytest.raises(ValidationError):
        Principal.model_validate(values)


@pytest.mark.parametrize("value", [True, 1.5, "1"])
def test_strict_integer(value: object) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(StrictInteger).validate_python(value)


@pytest.mark.parametrize("value", [float("inf"), float("nan"), True, "1.2"])
def test_finite_float(value: object) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(FiniteFloat).validate_python(value)


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity"), 1.5, "1.5", True])
def test_finite_decimal(value: object) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(FiniteDecimal).validate_python(value)


def test_numeric_and_course_success() -> None:
    assert TypeAdapter(StrictInteger).validate_python(1) == 1
    assert TypeAdapter(FiniteFloat).validate_python(1.5) == 1.5
    assert TypeAdapter(FiniteDecimal).validate_python(Decimal("75.0")) == Decimal("75.0")
    assert TypeAdapter(CourseId).validate_python("SYNTHETIC_1") == "SYNTHETIC_1"
    with pytest.raises(ValidationError):
        TypeAdapter(CourseId).validate_python("unapproved course!")


def test_domain_error() -> None:
    error = DomainError(ErrorCode.FORBIDDEN)
    assert error.code == "forbidden"
    assert str(error) == "Access denied."


def test_sockets_denied() -> None:
    from pytest_socket import SocketBlockedError

    with pytest.warns(UserWarning), pytest.raises(SocketBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)


def test_argon2id_login_enabled(jwt_secret: SecretStr) -> None:
    from argon2 import PasswordHasher

    encoded = PasswordHasher().hash(secrets.token_urlsafe(32))
    settings = Settings(
        jwt_secret=jwt_secret, cr_passcode_hash=encoded, faculty_passcode_hash=encoded
    )
    assert settings.cr_login_enabled and settings.faculty_login_enabled
    assert encoded not in settings.model_dump_json()
    wrong_type = encoded.replace("$argon2id$", "$argon2i$")
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, cr_passcode_hash=wrong_type)


def test_dotenv_precedence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, jwt_secret: SecretStr
) -> None:
    env_file = tmp_path / "temporary.env"
    env_file.write_text(f"JWT_SECRET={jwt_secret.get_secret_value()}\nAPP_ENV=development\n")
    monkeypatch.setenv("APP_ENV", "test")
    assert Settings.load(env_file).app_env == "test"
    assert Settings(env_file=env_file, app_env="development").app_env == "development"
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, deploy_ssh_key="unexpected")


def test_no_side_effect_files(jwt_secret: SecretStr, tmp_path: Path) -> None:
    before = set(tmp_path.iterdir())
    Settings(jwt_secret=jwt_secret)
    assert set(tmp_path.iterdir()) == before


def test_local_public_urls_require_development(jwt_secret: SecretStr) -> None:
    assert Settings(jwt_secret=jwt_secret, public_api_url="http://localhost:8000").public_api_url
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, app_env="test", public_api_url="http://localhost:8000")


def test_settings_collections_are_immutable_and_detached(jwt_secret: SecretStr) -> None:
    origins = ["http://localhost:5173"]
    hosts = ["localhost"]
    proxies = ["127.0.0.1/32"]
    settings = Settings(
        jwt_secret=jwt_secret,
        cors_origins=origins,
        allowed_hosts=hosts,
        trusted_proxy_cidrs=proxies,
    )
    origins.append("*")
    hosts.append("*")
    proxies.append("0.0.0.0/0")
    assert settings.cors_origins == ("http://localhost:5173",)
    assert settings.allowed_hosts == ("localhost",)
    assert settings.trusted_proxy_cidrs == ("127.0.0.1/32",)
    with pytest.raises(ValidationError):
        settings.cors_origins += ("*",)
    assert "*" not in settings.cors_origins


@pytest.mark.parametrize(
    "host",
    [
        "bad..example",
        "-bad.example",
        "bad-.example",
        "bad%00.example",
        "bad\x00.example",
        "127.1",
        "2130706433",
        "0x7f000001",
    ],
)
def test_invalid_host_syntax_rejected(jwt_secret: SecretStr, host: str) -> None:
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, allowed_hosts=[host])
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, cors_origins=["https://" + host])


@pytest.mark.parametrize(
    "origin",
    ["https://bad\x00host.example", "https://bad\x1fhost.example", "https://bad\x7fhost.example"],
)
def test_url_controls_rejected(jwt_secret: SecretStr, origin: str) -> None:
    with pytest.raises(ConfigurationError):
        Settings(jwt_secret=jwt_secret, cors_origins=[origin])


def test_production_canonical_loopback_rejected(jwt_secret: SecretStr) -> None:
    values = production(jwt_secret)
    values["public_api_url"] = "https://localhost."
    with pytest.raises(ConfigurationError):
        Settings(**values)


@pytest.mark.parametrize("host", ["0xservice", "api.example.org", "2001:db8::1"])
def test_valid_named_and_ip_hosts(jwt_secret: SecretStr, host: str) -> None:
    assert Settings(jwt_secret=jwt_secret, allowed_hosts=[host]).allowed_hosts == (host,)
