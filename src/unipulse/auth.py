import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator

from unipulse.config import (
    ACCESS_TOKEN_SECONDS,
    CLOCK_LEEWAY_SECONDS,
    HTTP_BODY_MAX_BYTES,
    JWT_ALGORITHM,
    Settings,
)
from unipulse.db import utc_text
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    Branch,
    Principal,
    PublicPrincipal,
    Role,
    Semester,
    StaffRole,
    StaffTokenRequest,
    StrictInteger,
    StrictModel,
    StrictSemester,
    StudentTokenRequest,
    TokenResponse,
)
from unipulse.repositories import SessionRepository

ISSUED_BRANCH: Branch = "CSE_AIML"
ISSUED_SEMESTER: Semester = 3
_REQUIRED_CLAIMS = ["sub", "jti", "role", "branch", "semester", "iss", "aud", "exp", "iat", "nbf"]
_TELEGRAM_AUTHORITY = object()
TELEGRAM_TOKEN_PATTERN = r"[1-9][0-9]{0,19}:[A-Za-z0-9_-]{1,256}"


class VerifiedTelegramChannel:
    def __init__(self, fingerprint: bytes, *, authority: object) -> None:
        if authority is not _TELEGRAM_AUTHORITY:
            raise DomainError(ErrorCode.FORBIDDEN)
        self._fingerprint = fingerprint
        self._authority = authority

    def __repr__(self) -> str:
        return "VerifiedTelegramChannel(<redacted>)"


def _telegram_fingerprint(settings: Settings) -> bytes:
    return hashlib.sha256(
        (
            settings.telegram_bot_token.get_secret_value()
            + "\0"
            + settings.telegram_webhook_secret.get_secret_value()
        ).encode()
    ).digest()


def verify_telegram_channel(
    values: tuple[str, ...], *, settings: Settings
) -> VerifiedTelegramChannel:
    expected = settings.telegram_webhook_secret.get_secret_value()
    token = settings.telegram_bot_token.get_secret_value()
    if not expected or not re.fullmatch(TELEGRAM_TOKEN_PATTERN, token):
        raise DomainError(ErrorCode.CONFIGURATION)
    if len(values) != 1 or not hmac.compare_digest(values[0].encode(), expected.encode()):
        raise DomainError(ErrorCode.FORBIDDEN)
    return VerifiedTelegramChannel(_telegram_fingerprint(settings), authority=_TELEGRAM_AUTHORITY)


def telegram_principal(
    channel: VerifiedTelegramChannel, sender_id: int, *, settings: Settings, now: datetime
) -> Principal:
    if (
        not isinstance(channel, VerifiedTelegramChannel)
        or channel._authority is not _TELEGRAM_AUTHORITY
        or not hmac.compare_digest(channel._fingerprint, _telegram_fingerprint(settings))
        or type(sender_id) is not int
        or not 1 <= sender_id <= 2**52 - 1
    ):
        raise DomainError(ErrorCode.FORBIDDEN)
    utc_text(now)
    bot_id = settings.telegram_bot_token.get_secret_value().split(":", 1)[0]
    digest = hmac.digest(
        settings.jwt_secret.get_secret_value().encode(),
        f"telegram:{bot_id}:{sender_id}".encode(),
        "sha256",
    )
    return Principal(
        subject=UUID(bytes=digest[:16]),
        role="student",
        branch=ISSUED_BRANCH,
        semester=ISSUED_SEMESTER,
        jti=uuid4(),
        expires_at=now + timedelta(seconds=ACCESS_TOKEN_SECONDS),
    )


class AuthErrorCode(StrEnum):
    INVALID_TOKEN = "invalid_token"
    INVALID_CREDENTIALS = "invalid_credentials"
    ROLE_DISABLED = "role_disabled"


class AuthenticationError(Exception):
    def __init__(self, code: AuthErrorCode) -> None:
        self.code = code
        self.status_code = 503 if code is AuthErrorCode.ROLE_DISABLED else 401
        messages: dict[AuthErrorCode, str] = {
            AuthErrorCode.INVALID_TOKEN: "Invalid or expired access token.",
            AuthErrorCode.INVALID_CREDENTIALS: "Invalid credentials.",
            AuthErrorCode.ROLE_DISABLED: "Role login is disabled.",
        }
        super().__init__(messages[code])


class TokenClaims(StrictModel):
    sub: UUID
    jti: UUID
    role: Role
    branch: Branch
    semester: StrictSemester
    iss: Annotated[str, Field(strict=True, min_length=1)]
    aud: Annotated[str, Field(strict=True, min_length=1)]
    exp: Annotated[StrictInteger, Field(ge=0)]
    iat: Annotated[StrictInteger, Field(ge=0)]
    nbf: Annotated[StrictInteger, Field(ge=0)]

    @field_validator("sub", "jti", mode="before")
    @classmethod
    def canonical_uuid(cls, value: object) -> object:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError("Canonical UUID required.")
        return value

    @model_validator(mode="after")
    def issuer_profile(self) -> Self:
        if (
            self.semester != ISSUED_SEMESTER
            or self.branch != ISSUED_BRANCH
            or self.exp - self.iat != ACCESS_TOKEN_SECONDS
            or self.nbf != self.iat
        ):
            raise ValueError("Invalid token profile.")
        return self


def _cohort(request: StudentTokenRequest) -> None:
    if request.branch != ISSUED_BRANCH or request.semester != ISSUED_SEMESTER:
        raise DomainError(ErrorCode.VALIDATION)


def _issue(role: Role, *, settings: Settings, sessions: SessionRepository) -> TokenResponse:
    now = sessions.database.clock()
    utc_text(now)
    now = now.astimezone(UTC).replace(microsecond=0)
    principal = Principal(
        subject=uuid4(),
        role=role,
        branch=ISSUED_BRANCH,
        semester=ISSUED_SEMESTER,
        jti=uuid4(),
        expires_at=now + timedelta(seconds=ACCESS_TOKEN_SECONDS),
    )
    claims: dict[str, object] = {
        "sub": str(principal.subject),
        "jti": str(principal.jti),
        "role": principal.role,
        "branch": principal.branch,
        "semester": principal.semester,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(principal.expires_at.timestamp()),
    }
    encoded = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)
    sessions.create(principal, issued_at=now)
    return TokenResponse(
        access_token=SecretStr(encoded),
        expires_in=ACCESS_TOKEN_SECONDS,
        principal=PublicPrincipal.from_principal(principal),
    )


def issue_student_token(
    request: StudentTokenRequest,
    *,
    settings: Settings,
    sessions: SessionRepository,
) -> TokenResponse:
    checked = StudentTokenRequest.model_validate(request.model_dump())
    _cohort(checked)
    return _issue("student", settings=settings, sessions=sessions)


def issue_staff_token(
    request: StaffTokenRequest,
    *,
    role: StaffRole,
    settings: Settings,
    sessions: SessionRepository,
) -> TokenResponse:
    checked = StaffTokenRequest.model_validate(
        {
            "branch": request.branch,
            "semester": request.semester,
            "passcode": request.passcode,
        }
    )
    _cohort(checked)
    if role == "cr":
        configured_hash = settings.cr_passcode_hash
    elif role == "faculty":
        configured_hash = settings.faculty_passcode_hash
    else:
        raise DomainError(ErrorCode.VALIDATION)
    if not configured_hash.get_secret_value():
        raise AuthenticationError(AuthErrorCode.ROLE_DISABLED)
    try:
        PasswordHasher().verify(
            configured_hash.get_secret_value(), checked.passcode.get_secret_value()
        )
    except VerifyMismatchError:
        raise AuthenticationError(AuthErrorCode.INVALID_CREDENTIALS) from None
    except (InvalidHashError, VerificationError):
        raise AuthenticationError(AuthErrorCode.ROLE_DISABLED) from None
    return _issue(role, settings=settings, sessions=sessions)


def verify_token(
    token: SecretStr,
    *,
    settings: Settings,
    sessions: SessionRepository,
) -> Principal:
    if (
        not isinstance(token, SecretStr)
        or not 0 < len(token.get_secret_value()) <= HTTP_BODY_MAX_BYTES
    ):
        raise AuthenticationError(AuthErrorCode.INVALID_TOKEN)
    try:
        payload: dict[str, object] = jwt.decode(
            token.get_secret_value(),
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            leeway=CLOCK_LEEWAY_SECONDS,
            options={
                "require": _REQUIRED_CLAIMS,
                "strict_aud": True,
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_nbf": True,
                "verify_iss": True,
                "verify_aud": True,
                "verify_sub": True,
                "verify_jti": True,
            },
        )
        claims = TokenClaims.model_validate(payload)
        principal = Principal(
            subject=claims.sub,
            jti=claims.jti,
            role=claims.role,
            branch=claims.branch,
            semester=claims.semester,
            expires_at=datetime.fromtimestamp(claims.exp, UTC),
        )
        issued_at = datetime.fromtimestamp(claims.iat, UTC)
    except (jwt.PyJWTError, ValidationError, ValueError, OverflowError, OSError):
        raise AuthenticationError(AuthErrorCode.INVALID_TOKEN) from None
    # JWT clock tolerance never extends the server session's absolute expiry.
    if not sessions.is_active(principal, issued_at=issued_at):
        raise AuthenticationError(AuthErrorCode.INVALID_TOKEN)
    return principal


def revoke_token(token: SecretStr, *, settings: Settings, sessions: SessionRepository) -> None:
    principal = verify_token(token, settings=settings, sessions=sessions)
    sessions.revoke(principal)
