import sqlite3
from functools import partial
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from unipulse.api.dependencies import CurrentPrincipal, Services, ServiceUnavailable, StaffPrincipal
from unipulse.attendance import calculate_attendance
from unipulse.auth import issue_staff_token, issue_student_token
from unipulse.calendar_export import export_ics
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    ApiErrorResponse,
    ApiTokenResponse,
    AttendanceInput,
    AttendanceRecord,
    AttendanceResult,
    AttendanceUpdate,
    AttendanceValues,
    AttendanceView,
    Capabilities,
    ChatQuestion,
    Conflict,
    CourseId,
    DeleteEventQuery,
    DocumentPage,
    Event,
    EventCreate,
    EventUpdate,
    Liveness,
    Occurrence,
    PublicPrincipal,
    QueryInteger,
    Readiness,
    ScheduleQuery,
    StaffTokenRequest,
    StudentTokenRequest,
)
from unipulse.rag.contracts import Answer
from unipulse.schedule import detect_conflicts


def errors(*statuses: int) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ApiErrorResponse} for status in statuses}


async def reject_scope_query(request: Request) -> None:
    if any(
        name in request.query_params
        for name in ("role", "owner", "subject", "filter", "provider", "branch", "semester")
    ):
        raise DomainError(ErrorCode.VALIDATION)


router = APIRouter(
    prefix="/api/v1",
    responses=errors(400, 401, 422, 503, 500),
    dependencies=[Depends(reject_scope_query)],
)
health_router = APIRouter()


@health_router.get("/health/live", response_model=Liveness)
async def live() -> Liveness:
    return Liveness()


@health_router.get("/health/ready", response_model=Readiness, responses={503: {"model": Readiness}})
async def ready(services: Services, response: Response) -> Readiness:
    try:
        database_ready = await services.run(services.database_ready)
    except (OSError, RuntimeError, DomainError, ServiceUnavailable):
        database_ready = False
    except sqlite3.Error:
        database_ready = False
    local_model_ready = await services.model_ready() if database_ready else False
    available = database_ready and local_model_ready
    response.status_code = 200 if available else 503
    return Readiness(
        status="ready" if available else "unavailable",
        database_ready=database_ready,
        local_model_ready=local_model_ready,
    )


@router.post("/auth/student", response_model=ApiTokenResponse)
async def student_login(payload: StudentTokenRequest, services: Services) -> ApiTokenResponse:
    result = await services.run(
        partial(
            issue_student_token, payload, settings=services.settings, sessions=services.sessions
        )
    )
    return ApiTokenResponse.model_validate(result.to_payload())


@router.post("/auth/cr", response_model=ApiTokenResponse)
async def cr_login(payload: StaffTokenRequest, services: Services) -> ApiTokenResponse:
    result = await services.run(
        partial(
            issue_staff_token,
            payload,
            role="cr",
            settings=services.settings,
            sessions=services.sessions,
        )
    )
    return ApiTokenResponse.model_validate(result.to_payload())


@router.post("/auth/faculty", response_model=ApiTokenResponse)
async def faculty_login(payload: StaffTokenRequest, services: Services) -> ApiTokenResponse:
    result = await services.run(
        partial(
            issue_staff_token,
            payload,
            role="faculty",
            settings=services.settings,
            sessions=services.sessions,
        )
    )
    return ApiTokenResponse.model_validate(result.to_payload())


@router.get("/auth/me", response_model=PublicPrincipal)
async def me(principal: CurrentPrincipal) -> PublicPrincipal:
    return PublicPrincipal.from_principal(principal)


@router.post("/auth/logout", status_code=204)
async def logout(principal: CurrentPrincipal, services: Services) -> Response:
    await services.run(partial(services.sessions.revoke, principal))
    return Response(status_code=204)


@router.get("/capabilities", response_model=Capabilities)
async def capabilities(principal: CurrentPrincipal, services: Services) -> Capabilities:
    model_ready = await services.model_ready()
    reasons: list[str] = []
    if not model_ready:
        reasons.append("LOCAL_MODEL_UNAVAILABLE")
    if services.settings.llm_mode == "live":
        reasons.append("REMOTE_CAPABILITY_UNVERIFIED")
    if services.settings.search_backend == "azure":
        reasons.append("AZURE_CAPABILITY_UNVERIFIED")
    return Capabilities(
        rag_mode=services.settings.llm_mode,
        search_backend=services.settings.search_backend,
        local_model_ready=model_ready,
        remote_ai_enabled=services.settings.allow_remote_ai,
        cr_login_enabled=services.settings.cr_login_enabled,
        faculty_login_enabled=services.settings.faculty_login_enabled,
        degraded_reasons=tuple(reasons),
    )


def attendance_view(record: AttendanceRecord) -> AttendanceView:
    values = AttendanceInput(
        classes_held=record.held, classes_attended=record.attended, min_required_pct=record.target
    )
    return AttendanceView(
        **values.model_dump(),
        course_id=record.course_id,
        version=record.version,
        calculation=calculate_attendance(values),
    )


@router.get("/attendance", response_model=list[AttendanceView])
async def attendance(principal: CurrentPrincipal, services: Services) -> list[AttendanceView]:
    def read() -> list[AttendanceView]:
        return [attendance_view(record) for record in services.attendance.list(principal)]

    return await services.run(read)


@router.put("/attendance/{course_id}", response_model=AttendanceView, responses=errors(409))
async def save_attendance(
    course_id: CourseId, payload: AttendanceUpdate, principal: CurrentPrincipal, services: Services
) -> AttendanceView:
    def save() -> AttendanceView:
        record = services.attendance.save(
            principal,
            course_id,
            AttendanceValues(
                held=payload.classes_held,
                attended=payload.classes_attended,
                target=payload.min_required_pct,
            ),
            expected_version=payload.expected_version or None,
        )
        return attendance_view(record)

    return await services.run(save)


@router.post("/attendance/calculate", response_model=AttendanceResult)
async def calculate(
    payload: AttendanceInput, principal: CurrentPrincipal, services: Services
) -> AttendanceResult:
    return await services.run(partial(calculate_attendance, payload))


@router.get("/schedule", response_model=list[Occurrence])
async def schedule(
    query: Annotated[ScheduleQuery, Query()], principal: CurrentPrincipal, services: Services
) -> list[Occurrence]:
    return await services.run(partial(services.occurrences, principal, query))


@router.post("/schedule", response_model=Event, status_code=201, responses=errors(403, 404, 409))
async def create_event(
    payload: EventCreate, principal: StaffPrincipal, services: Services
) -> Event:
    if payload.allowed_roles is not None and principal.role != "faculty":
        raise DomainError(ErrorCode.FORBIDDEN)
    return await services.run(
        lambda: services.events.create(principal, payload.to_event(principal, uuid4()))
    )


@router.patch("/schedule/{event_id}", response_model=Event, responses=errors(403, 404, 409))
async def update_event(
    event_id: UUID, payload: EventUpdate, principal: StaffPrincipal, services: Services
) -> Event:
    return await services.run(partial(services.update_event, principal, event_id, payload))


@router.delete("/schedule/{event_id}", status_code=204, responses=errors(403, 404, 409))
async def delete_event(
    event_id: UUID,
    query: Annotated[DeleteEventQuery, Query()],
    principal: StaffPrincipal,
    services: Services,
) -> Response:
    await services.run(partial(services.delete_event, principal, event_id, query.expected_version))
    return Response(status_code=204)


@router.get("/conflicts", response_model=list[Conflict])
async def conflicts(
    query: Annotated[ScheduleQuery, Query()], principal: CurrentPrincipal, services: Services
) -> list[Conflict]:
    return await services.run(lambda: detect_conflicts(services.occurrences(principal, query)))


@router.get(
    "/calendar.ics",
    response_class=Response,
    responses={
        200: {
            "content": {"text/calendar": {"schema": {"type": "string"}}},
            "headers": {"Content-Disposition": {"schema": {"type": "string"}}},
        }
    },
)
async def calendar(
    query: Annotated[ScheduleQuery, Query()], principal: CurrentPrincipal, services: Services
) -> Response:
    content = await services.run(
        lambda: export_ics(services.occurrences(principal, query), services.database.clock())
    )
    return Response(
        content,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="unipulse.ics"'},
    )


@router.post("/chat", response_model=Answer)
async def chat(payload: ChatQuestion, principal: CurrentPrincipal, services: Services) -> Answer:
    return await services.answers.answer_question(payload.question, principal)


@router.get("/documents/{doc_id}/pages/{page}", response_model=DocumentPage, responses=errors(404))
async def page(
    doc_id: Annotated[str, Path(pattern=r"^[A-Z0-9_-]{1,64}$")],
    page: Annotated[QueryInteger, Path(ge=1, le=300)],
    principal: CurrentPrincipal,
    services: Services,
) -> DocumentPage:
    return await services.run(partial(services.page, principal, doc_id, page))


@router.get(
    "/documents/{doc_id}/file",
    response_class=Response,
    responses={
        **errors(404),
        200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}},
    },
)
async def document_file(
    doc_id: Annotated[str, Path(pattern=r"^[A-Z0-9_-]{1,64}$")],
    principal: CurrentPrincipal,
    services: Services,
) -> Response:
    content = await services.ingest.read_pdf(principal, doc_id)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{doc_id}.pdf"'},
    )
