import base64
import json
import secrets
from datetime import datetime, timedelta
from typing import Literal
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from unipulse import Settings
from unipulse.auth import (
    AuthenticationError,
    AuthErrorCode,
    issue_staff_token,
    issue_student_token,
    revoke_token,
    verify_token,
)
from unipulse.db import utc_text
from unipulse.errors import DomainError
from unipulse.models import (
    AttendanceValues,
    StaffTokenRequest,
    StudentTokenRequest,
    TokenResponse,
)
from unipulse.repositories import AttendanceRepository, SessionRepository


def student(settings: Settings, sessions: SessionRepository) -> TokenResponse:
    return issue_student_token(
        StudentTokenRequest(branch="CSE_AIML", semester=3), settings=settings, sessions=sessions
    )


def signed(settings: Settings, claims: dict[str, object], algorithm: str = "HS256") -> SecretStr:
    return SecretStr(
        jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=algorithm)
    )


def claims_for(response: TokenResponse, settings: Settings) -> dict[str, object]:
    claims: dict[str, object] = jwt.decode(
        response.access_token.get_secret_value(),
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
    )
    return claims


def session_count(sessions: SessionRepository) -> int:
    with sessions.database.connect() as connection:
        result: int = connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0]
        return result


def assert_invalid(token: SecretStr, settings: Settings, sessions: SessionRepository) -> None:
    with pytest.raises(AuthenticationError) as caught:
        verify_token(token, settings=settings, sessions=sessions)
    assert caught.value.code is AuthErrorCode.INVALID_TOKEN
    assert caught.value.status_code == 401
    assert caught.value.__cause__ is None


def test_student_roundtrip_owner_isolation(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    now: datetime,
) -> None:
    first = student(auth_settings, auth_sessions)
    second = student(auth_settings, auth_sessions)
    one = verify_token(first.access_token, settings=auth_settings, sessions=auth_sessions)
    two = verify_token(second.access_token, settings=auth_settings, sessions=auth_sessions)
    assert one.role == two.role == "student"
    assert one.subject != two.subject and one.jti != two.jti
    assert one.expires_at == now + timedelta(hours=1)
    assert first.expires_in == 3600 and first.token_type == "bearer"
    assert auth_sessions.is_active(one) and auth_sessions.is_active(two)
    repository = AttendanceRepository(auth_sessions.database)
    repository.save(one, "OWNER", AttendanceValues(held=4, attended=3))
    assert repository.get(two, "OWNER") is None
    assert repository.list(two) == []
    payload = first.to_payload()
    assert set(payload) == {"access_token", "token_type", "expires_in", "principal"}
    assert "jti" not in payload["principal"]
    assert SecretStr(payload["access_token"]) == first.access_token


@pytest.mark.parametrize("role", ["cr", "faculty"])
def test_staff_roundtrip(
    staff_settings: Settings,
    staff_passcode: SecretStr,
    auth_sessions: SessionRepository,
    role: Literal["cr", "faculty"],
) -> None:
    request = StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=staff_passcode)
    response = issue_staff_token(
        request, role=role, settings=staff_settings, sessions=auth_sessions
    )
    principal = verify_token(response.access_token, settings=staff_settings, sessions=auth_sessions)
    assert principal.role == role
    assert principal.branch == "CSE_AIML" and principal.semester == 3
    assert auth_sessions.is_active(principal)


@pytest.mark.parametrize("role", ["cr", "faculty"])
def test_disabled_staff_role(
    auth_settings: Settings,
    staff_passcode: SecretStr,
    auth_sessions: SessionRepository,
    role: Literal["cr", "faculty"],
) -> None:
    with pytest.raises(AuthenticationError) as caught:
        issue_staff_token(
            StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=staff_passcode),
            role=role,
            settings=auth_settings,
            sessions=auth_sessions,
        )
    assert caught.value.code is AuthErrorCode.ROLE_DISABLED
    assert caught.value.status_code == 503
    assert session_count(auth_sessions) == 0


@pytest.mark.parametrize("role", ["cr", "faculty"])
def test_wrong_staff_passcode(
    staff_settings: Settings,
    auth_sessions: SessionRepository,
    role: Literal["cr", "faculty"],
) -> None:
    request = StaffTokenRequest(
        branch="CSE_AIML", semester=3, passcode=SecretStr(secrets.token_urlsafe(24))
    )
    with pytest.raises(AuthenticationError) as caught:
        issue_staff_token(request, role=role, settings=staff_settings, sessions=auth_sessions)
    assert caught.value.code is AuthErrorCode.INVALID_CREDENTIALS
    assert caught.value.status_code == 401
    assert session_count(auth_sessions) == 0


@pytest.mark.parametrize(
    "values",
    [
        {"role": "faculty"},
        {"owner": str(uuid4())},
        {"semester": True},
        {"semester": "3"},
        {"branch": "CSE"},
        {"semester": 9},
        {"passcode": "unrequested"},
    ],
)
def test_student_request_cannot_choose_identity(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    values: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        request = StudentTokenRequest.model_validate({"branch": "CSE_AIML", "semester": 3} | values)
        issue_student_token(request, settings=auth_settings, sessions=auth_sessions)
    assert session_count(auth_sessions) == 0


@pytest.mark.parametrize("semester", [1, 2, 4, 8])
def test_only_initial_cohort_can_issue(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    semester: int,
) -> None:
    request = StudentTokenRequest.model_validate({"branch": "CSE_AIML", "semester": semester})
    with pytest.raises(DomainError):
        issue_student_token(request, settings=auth_settings, sessions=auth_sessions)
    assert session_count(auth_sessions) == 0


@pytest.mark.parametrize("extra", [{"role": "faculty"}, {"subject": str(uuid4())}])
def test_staff_request_forbids_unknown_fields(
    staff_passcode: SecretStr, extra: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        StaffTokenRequest.model_validate(
            {"branch": "CSE_AIML", "semester": 3, "passcode": staff_passcode} | extra
        )


@pytest.mark.parametrize("length", [0, 11, 129])
def test_staff_passcode_bounds(length: int) -> None:
    with pytest.raises(ValidationError) as caught:
        StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=SecretStr("x" * length))
    assert "input_value" not in str(caught.value)


def test_forged_signature(auth_settings: Settings, auth_sessions: SessionRepository) -> None:
    response = student(auth_settings, auth_sessions)
    claims = claims_for(response, auth_settings)
    forged = SecretStr(jwt.encode(claims, secrets.token_urlsafe(32), algorithm="HS256"))
    assert_invalid(forged, auth_settings, auth_sessions)


@pytest.mark.parametrize("algorithm", ["none", "HS384", "HS512"])
def test_wrong_algorithm(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    algorithm: str,
) -> None:
    auth_settings = Settings(jwt_secret=SecretStr(secrets.token_urlsafe(64)), app_env="test")
    response = student(auth_settings, auth_sessions)
    claims = claims_for(response, auth_settings)
    key = "" if algorithm == "none" else auth_settings.jwt_secret.get_secret_value()
    token = SecretStr(jwt.encode(claims, key, algorithm=algorithm))
    assert_invalid(token, auth_settings, auth_sessions)


def test_unsigned_payload_tampering(
    auth_settings: Settings, auth_sessions: SessionRepository
) -> None:
    response = student(auth_settings, auth_sessions)
    header, _, signature = response.access_token.get_secret_value().split(".")
    claims = claims_for(response, auth_settings) | {"role": "faculty"}
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    assert_invalid(SecretStr(".".join((header, payload, signature))), auth_settings, auth_sessions)


@pytest.mark.parametrize(
    "claim,value",
    [
        ("iss", "another-issuer"),
        ("aud", "another-audience"),
        ("aud", ["unipulse-clients"]),
        ("role", "admin"),
        ("role", 1),
        ("branch", "CSE"),
        ("semester", 4),
        ("semester", True),
        ("semester", "3"),
        ("sub", "not-a-uuid"),
        ("jti", "not-a-uuid"),
        ("sub", 123),
        ("jti", str(uuid4())),
        ("sub", str(uuid4())),
        ("exp", True),
        ("iat", "invalid"),
        ("nbf", 1.5),
        ("extra", "forbidden"),
    ],
)
def test_signed_invalid_claims(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    claim: str,
    value: object,
) -> None:
    claims = claims_for(student(auth_settings, auth_sessions), auth_settings)
    claims[claim] = value
    assert_invalid(signed(auth_settings, claims), auth_settings, auth_sessions)


@pytest.mark.parametrize(
    "claim", ["sub", "jti", "role", "branch", "semester", "iss", "aud", "exp", "iat", "nbf"]
)
def test_required_claims(
    auth_settings: Settings, auth_sessions: SessionRepository, claim: str
) -> None:
    claims = claims_for(student(auth_settings, auth_sessions), auth_settings)
    del claims[claim]
    assert_invalid(signed(auth_settings, claims), auth_settings, auth_sessions)


@pytest.mark.parametrize("offset", [-7200, 31])
def test_expired_and_not_yet_valid(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    now: datetime,
    offset: int,
) -> None:
    claims = claims_for(student(auth_settings, auth_sessions), auth_settings)
    start = int(now.timestamp()) + offset
    claims.update(iat=start, nbf=start, exp=start + 3600)
    assert_invalid(signed(auth_settings, claims), auth_settings, auth_sessions)


def test_claims_match_session_and_revocation(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
) -> None:
    first = student(auth_settings, auth_sessions)
    second = student(auth_settings, auth_sessions)
    revoke_token(first.access_token, settings=auth_settings, sessions=auth_sessions)
    assert_invalid(first.access_token, auth_settings, auth_sessions)
    assert verify_token(second.access_token, settings=auth_settings, sessions=auth_sessions)
    with auth_sessions.database.connect() as connection:
        connection.execute(
            "UPDATE auth_sessions SET role=? WHERE subject=?",
            ("faculty", str(second.principal.subject)),
        )
    assert_invalid(second.access_token, auth_settings, auth_sessions)


@pytest.mark.parametrize(
    "column,value",
    [
        ("role", "faculty"),
        ("semester", 4),
        ("subject", str(uuid4())),
    ],
)
def test_signed_session_claim_mismatch(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    column: str,
    value: object,
) -> None:
    response = student(auth_settings, auth_sessions)
    claims = claims_for(response, auth_settings)
    claims["sub" if column == "subject" else column] = value
    assert_invalid(signed(auth_settings, claims), auth_settings, auth_sessions)


def test_deleted_or_expired_session(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    now: datetime,
) -> None:
    response = student(auth_settings, auth_sessions)
    with auth_sessions.database.connect() as connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE subject=?", (str(response.principal.subject),)
        )
    assert_invalid(response.access_token, auth_settings, auth_sessions)
    response = student(auth_settings, auth_sessions)
    auth_sessions.database.clock = lambda: now + timedelta(hours=1)
    assert_invalid(response.access_token, auth_settings, auth_sessions)


def test_redacted_secret_surfaces(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    staff_passcode: SecretStr,
) -> None:
    response = student(auth_settings, auth_sessions)
    request = StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=staff_passcode)
    surfaces = (
        repr(response),
        str(response),
        response.model_dump_json(),
        str(response.model_dump()),
        repr(request),
        str(request),
        request.model_dump_json(),
    )
    assert all(response.access_token.get_secret_value() not in surface for surface in surfaces)
    assert all(staff_passcode.get_secret_value() not in surface for surface in surfaces)
    assert "jti" not in type(response.principal).model_fields
    with pytest.raises(AuthenticationError) as caught:
        verify_token(
            SecretStr("malformed-sensitive-token"), settings=auth_settings, sessions=auth_sessions
        )
    assert "malformed-sensitive-token" not in str(caught.value)


@pytest.mark.parametrize("value", ["", "malformed", "x" * 65537])
def test_malformed_tokens(
    auth_settings: Settings, auth_sessions: SessionRepository, value: str
) -> None:
    assert_invalid(SecretStr(value), auth_settings, auth_sessions)


@pytest.mark.parametrize(
    "jwt_clock_offset,accepted", [(-31, False), (-30, True), (3629, True), (3630, False)]
)
def test_jwt_clock_leeway_boundaries(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    now: datetime,
    monkeypatch: pytest.MonkeyPatch,
    jwt_clock_offset: int,
    accepted: bool,
) -> None:
    from datetime import tzinfo

    import jwt.api_jwt

    response = student(auth_settings, auth_sessions)

    class VerifierDatetime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            value = now + timedelta(seconds=jwt_clock_offset)
            return value.astimezone(tz) if tz is not None else value.replace(tzinfo=None)

    monkeypatch.setattr(jwt.api_jwt, "datetime", VerifierDatetime)
    if accepted:
        assert verify_token(response.access_token, settings=auth_settings, sessions=auth_sessions)
    else:
        assert_invalid(response.access_token, auth_settings, auth_sessions)


def test_stored_issue_time_must_match(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    now: datetime,
) -> None:
    response = student(auth_settings, auth_sessions)
    with auth_sessions.database.connect() as connection:
        connection.execute(
            "UPDATE auth_sessions SET issued_at=? WHERE subject=?",
            (utc_text(now - timedelta(seconds=1)), str(response.principal.subject)),
        )
    assert_invalid(response.access_token, auth_settings, auth_sessions)


def test_staff_passcodes_are_role_specific(
    staff_settings: Settings,
    staff_passcode: SecretStr,
    auth_sessions: SessionRepository,
) -> None:
    from argon2 import PasswordHasher

    faculty_passcode = SecretStr(secrets.token_urlsafe(24))
    settings = Settings(
        jwt_secret=staff_settings.jwt_secret,
        app_env="test",
        cr_passcode_hash=staff_settings.cr_passcode_hash,
        faculty_passcode_hash=PasswordHasher().hash(faculty_passcode.get_secret_value()),
    )
    with pytest.raises(AuthenticationError) as caught:
        issue_staff_token(
            StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=staff_passcode),
            role="faculty",
            settings=settings,
            sessions=auth_sessions,
        )
    assert caught.value.code is AuthErrorCode.INVALID_CREDENTIALS
    assert session_count(auth_sessions) == 0
    response = issue_staff_token(
        StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=faculty_passcode),
        role="faculty",
        settings=settings,
        sessions=auth_sessions,
    )
    assert (
        verify_token(response.access_token, settings=settings, sessions=auth_sessions).role
        == "faculty"
    )


def test_issuance_failure_does_not_return_unpersisted_token(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unipulse.db import DatabaseBusyError
    from unipulse.models import Principal, SessionRecord

    def fail_create(principal: Principal, *, issued_at: datetime) -> SessionRecord:
        raise DatabaseBusyError()

    monkeypatch.setattr(auth_sessions, "create", fail_create)
    with pytest.raises(DatabaseBusyError):
        student(auth_settings, auth_sessions)
    assert session_count(auth_sessions) == 0


def test_token_profile_lifetime_and_issued_claims_are_fixed(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
) -> None:
    response = student(auth_settings, auth_sessions)
    claims = claims_for(response, auth_settings)
    issued = claims["iat"]
    assert isinstance(issued, int)
    assert claims["nbf"] == issued and claims["exp"] == issued + 3600
    for updates in ({"exp": issued + 86400}, {"nbf": issued - 1}, {"iat": float(issued)}):
        assert_invalid(signed(auth_settings, claims | updates), auth_settings, auth_sessions)


def test_unknown_claim_rejected_before_session_read(
    auth_settings: Settings,
    auth_sessions: SessionRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unipulse.models import Principal

    claims = claims_for(student(auth_settings, auth_sessions), auth_settings)

    def must_not_query(principal: Principal, *, issued_at: datetime | None = None) -> bool:
        pytest.fail("Invalid claims must be rejected before querying session state")

    monkeypatch.setattr(auth_sessions, "is_active", must_not_query)
    assert_invalid(signed(auth_settings, claims | {"role": "admin"}), auth_settings, auth_sessions)


def test_invalid_utf8_passcode_is_schema_error() -> None:
    with pytest.raises(ValidationError):
        StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=SecretStr("\ud800" * 12))
