import ipaddress
import json
import re
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from argon2 import extract_parameters
from argon2.exceptions import InvalidHashError
from argon2.low_level import Type
from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError
from pydantic_settings.sources import DotEnvSettingsSource, EnvSettingsSource

from unipulse.errors import ConfigurationError

ACCESS_TOKEN_SECONDS = 3600
CLOCK_LEEWAY_SECONDS = 30
RESPONSE_CACHE_SECONDS = 86400
QUESTION_MIN_CHARS = 1
QUESTION_MAX_CHARS = 500
HTTP_BODY_MAX_BYTES = 64 * 1024
PDF_MAX_BYTES = 20 * 1024 * 1024
PDF_MAX_PAGES = 300
PDF_MAX_CHUNKS = 5000
CHUNK_CHARS = 1200
CHUNK_OVERLAP_CHARS = 150
EMBEDDING_BATCH_SIZE = 32
RETRIEVAL_TOP_K = 8
RETRIEVAL_CANDIDATES = 30
RRF_CONSTANT = 60
ANSWER_MAX_SENTENCES = 8
ANSWER_MAX_CHARS = 4000
EVENT_QUERY_MAX_DAYS = 366
EVENT_QUERY_MAX_OCCURRENCES = 1000
EVENT_TITLE_MAX_CHARS = 120
EVENT_DESCRIPTION_MAX_CHARS = 500
ATTENDANCE_MAX_COUNT = 100000
LOCAL_EMBEDDING_DIMENSIONS = 384
PROVIDER_ATTEMPT_SECONDS = 8.0
PROVIDER_TOTAL_SECONDS = 18.0
PROVIDER_CIRCUIT_SECONDS = 60.0
CACHE_SINGLE_FLIGHT_LIMIT = 64
CACHE_SINGLE_FLIGHT_SECONDS = 20.0
CACHE_MAX_ROWS = 10000
JWT_ALGORITHM = "HS256"

_DEPLOYMENT_KEYS = frozenset(
    {
        "API_DOMAIN",
        "ACME_EMAIL",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_PAGES_PROJECT",
        "DEPLOY_HOST",
        "DEPLOY_USER",
        "DEPLOY_SSH_KEY",
        "DEPLOY_HOST_KEY",
    }
)


def _loopback(host: str) -> bool:
    normalized = host.lower().removesuffix(".")
    if normalized in {"localhost", "testserver"} or normalized.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _valid_host(host: str) -> bool:
    if not host or "%" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    normalized = host.removesuffix(".")
    if len(normalized) > 253 or normalized.isdecimal():
        return False
    labels = normalized.split(".")
    if all(re.fullmatch(r"(?:[0-9]+|0[xX][0-9a-fA-F]+)", label) for label in labels):
        return False
    return all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label) for label in labels
    )


def _url(value: str, *, production: bool, origin: bool = False) -> str:
    parsed = urlsplit(value)
    host = parsed.hostname
    if (
        not host
        or not _valid_host(host)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or "*" in value
        or any(character.isspace() for character in value)
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
        or parsed.scheme not in {"http", "https"}
        or (origin and parsed.path not in {"", "/"})
    ):
        raise ValueError("Invalid URL.")
    _ = parsed.port
    loopback = _loopback(host)
    if (production and loopback) or (parsed.scheme != "https" and (production or not loopback)):
        raise ValueError("HTTPS required.")
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="forbid",
        case_sensitive=False,
        env_file=None,
        hide_input_in_errors=True,
        frozen=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_path: Path = Path("./var/unipulse.sqlite3")
    document_root: Path = Path("./var/documents")
    model_cache_dir: Path = Path("./var/models")
    jwt_secret: SecretStr = Field(exclude=True, repr=False)
    jwt_issuer: str = Field(default="unipulse", min_length=1)
    jwt_audience: str = Field(default="unipulse-clients", min_length=1)
    unipulse_access_token: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    cr_passcode_hash: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    faculty_passcode_hash: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    cors_origins: Annotated[tuple[str, ...], NoDecode] = ("http://localhost:5173",)
    allowed_hosts: Annotated[tuple[str, ...], NoDecode] = ("localhost", "127.0.0.1", "testserver")
    trusted_proxy_cidrs: Annotated[tuple[str, ...], NoDecode] = ()
    search_backend: Literal["local", "azure"] = "local"
    azure_search_endpoint: str = ""
    azure_search_index: str = Field(default="unipulse-chunks", min_length=1)
    azure_search_api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    azure_search_semantic: Literal["off", "free"] = "off"
    llm_mode: Literal["extractive", "live"] = "extractive"
    gemini_api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    gemini_chat_model: str = ""
    gemini_embedding_model: str = ""
    groq_api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    groq_chat_model: str = "llama-3.3-70b-versatile"
    embedding_provider: Literal["local", "gemini"] = "local"
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"
    allow_remote_ai: bool = False
    free_tier_confirmed: bool = False
    telemetry_backend: Literal["auto", "local", "traceguard"] = "auto"
    traceguard_path: Path = Field(default_factory=lambda: Path("../traceguard").resolve())
    telegram_bot_token: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    telegram_webhook_secret: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    public_api_url: str = ""
    public_web_url: str = ""
    vite_api_base_url: str = ""

    def __init__(self, *, env_file: Path | None = None, **values: object) -> None:
        try:
            source: dict[str, object] = DotEnvSettingsSource(type(self), env_file=env_file)()
            dotenv: dict[str, object] = {
                key: value for key, value in source.items() if key.upper() not in _DEPLOYMENT_KEYS
            }
            environment: dict[str, object] = dict(EnvSettingsSource(type(self))())
            BaseModel.__init__(self, **(dotenv | environment | values))
        except (ValidationError, SettingsError, ValueError, TypeError):
            raise ConfigurationError() from None

    def __repr__(self) -> str:
        return "Settings(<redacted>)"

    def __str__(self) -> str:
        return repr(self)

    @classmethod
    def load(cls, env_file: Path | None = None) -> Self:
        return cls(env_file=env_file)

    @field_validator("cors_origins", "allowed_hosts", "trusted_proxy_cidrs", mode="before")
    @classmethod
    def json_list(cls, value: object) -> object:
        if isinstance(value, str):
            decoded: object = json.loads(value)
            if not isinstance(decoded, list):
                raise ValueError("JSON array required.")
            return decoded
        return value

    @field_validator("jwt_secret")
    @classmethod
    def strong_secret(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if (
            len(raw.encode()) < 32
            or len(set(raw)) < 16
            or raw in (raw + raw)[1:-1]
            or any(
                word in raw.lower()
                for word in ("example", "changeme", "change-me", "secret", "password")
            )
        ):
            raise ValueError("JWT secret is weak.")
        return value

    @field_validator("cr_passcode_hash", "faculty_passcode_hash")
    @classmethod
    def passcode_hash(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if raw and not re.fullmatch(
            r"\$argon2id\$v=19\$m=[1-9][0-9]*,t=[1-9][0-9]*,p=[1-9][0-9]*\$[A-Za-z0-9+/]{11,}\$[A-Za-z0-9+/]{22,}",
            raw,
        ):
            raise ValueError("Argon2id hash required.")
        if raw:
            try:
                parameters = extract_parameters(raw)
            except InvalidHashError:
                raise ValueError("Argon2id hash required.") from None
            if parameters.type is not Type.ID or parameters.version != 19:
                raise ValueError("Argon2id hash required.")
        return value

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def proxy_networks(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        networks: list[str] = []
        for value in values:
            network = ipaddress.ip_network(value, strict=True)
            if isinstance(network, ipaddress.IPv6Network):
                mapped = network.network_address.ipv4_mapped
                if mapped is not None:
                    network = ipaddress.IPv4Network((mapped, network.prefixlen - 96), strict=True)
            if not network.is_private or network.prefixlen == 0:
                raise ValueError("Internal proxy network required.")
            networks.append(str(network))
        return tuple(networks)

    @model_validator(mode="after")
    def validate_security(self) -> Self:
        production = self.app_env == "production"
        if production:
            for path in (self.database_path, self.document_root, self.model_cache_dir):
                resolved = path.resolve()
                if (
                    not path.is_absolute()
                    or not resolved.is_relative_to("/data")
                    or resolved == Path("/data")
                ):
                    raise ValueError("Production paths must be under /data.")
        if not self.allowed_hosts or not self.cors_origins:
            raise ValueError("Explicit hosts and origins required.")
        for host in self.allowed_hosts:
            if not _valid_host(host):
                raise ValueError("Explicit host required.")
            if production and _loopback(host):
                raise ValueError("Production hostname required.")
        for origin in self.cors_origins:
            _url(origin, production=production, origin=True)
        for url in (self.public_api_url, self.public_web_url, self.vite_api_base_url):
            if url:
                _url(url, production=self.app_env != "development", origin=True)
            elif production:
                raise ValueError("Production URLs required.")
        if self.azure_search_endpoint:
            _url(self.azure_search_endpoint, production=True, origin=True)
        if self.search_backend == "azure" and not (
            self.azure_search_endpoint and self.azure_search_api_key.get_secret_value()
        ):
            raise ValueError("Azure configuration incomplete.")
        remote = self.llm_mode == "live" or self.embedding_provider == "gemini"
        if remote and not (self.allow_remote_ai and self.free_tier_confirmed):
            raise ValueError("Remote AI requires explicit eligibility gates.")
        if self.llm_mode == "live" and not (
            (self.gemini_api_key.get_secret_value() and self.gemini_chat_model)
            or (self.groq_api_key.get_secret_value() and self.groq_chat_model)
        ):
            raise ValueError("Live model configuration incomplete.")
        if self.embedding_provider == "gemini" and not (
            self.gemini_api_key.get_secret_value() and self.gemini_embedding_model
        ):
            raise ValueError("Embedding configuration incomplete.")
        token = self.telegram_bot_token.get_secret_value()
        webhook = self.telegram_webhook_secret.get_secret_value()
        if bool(token) != bool(webhook) or (
            webhook and not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", webhook)
        ):
            raise ValueError("Telegram configuration incomplete or invalid.")
        return self

    @property
    def cr_login_enabled(self) -> bool:
        return bool(self.cr_passcode_hash.get_secret_value())

    @property
    def faculty_login_enabled(self) -> bool:
        return bool(self.faculty_passcode_hash.get_secret_value())
