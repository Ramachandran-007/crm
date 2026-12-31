"""FastAPI application (HTTP edge only). Business rules live in framework-free modules.

Routes: ``POST /v1/goals``, ``GET /v1/goals/{goal_id}``, ``POST /v1/goals/{goal_id}/commands``,
``GET /v1/goals/{goal_id}/events``, ``GET /health/live``, ``GET /health/ready``.
No docs/OpenAPI routes, no slash redirects.

``POST /v1/goals`` runs ``revenueos_contracts.ERROR_CHECK_ORDER`` (routing + Q-71 (Q-9)) exactly; the first
failing step wins and the response carries one code (docs/contracts/HTTP_ERRORS.md §2.2):

  - route          404  no route matches the path (any method): ``not_found``
  - method         405  the path matches, the method is not served: ``method_not_allowed`` + ``Allow``
                        (both decided by the router from the request line only: no body byte is
                        read, no auth, no tenant state; contracts 0.3.1, Q-66 (ADR-Q7))
  1 body_size      413  streaming byte count (and a declared Content-Length fast path)
  2 content_type   415  application/json, no content coding
  3 authn          401  EdDSA token (D-11); unknown tenant, or ``agent`` with a human role
                        (D-47, every route) -> the same 401 (reason in logs only)
  4 tenant/capab.  403  tenant status read from the DB on every request, then goal.create
  5 rate_and_spend 429  no rate limiter yet (test-only forcing). ``spend_cap_reached`` while less than one
                        model call is left in the tenant's day or in the month (S04), with the exact
                        seconds until that window ends; a replay of an accepted goal gets it too. If
                        the counters cannot be read: 503
  6 parse_canonical 422 parse_json_strict (number rule), then Idempotency-Key syntax
  7 idempotency    409  read-only lookup; same principal + fingerprint -> replay stored 202
  8 validation     422  GoalCreateV1 + deadline window; all field errors listed
  9 write               one transaction (D-09) -> 202 / race-loser replay 202 / 409 / 503

``GET /v1/goals/{id}``: 401 -> 403 (tenant status, goal.read) -> 429 -> 422 (malformed id) ->
404 (missing or other tenant, same body) -> 200 ``GoalReadV1``.

``POST /v1/goals/{id}/commands`` (S02) runs ``revenueos_contracts.COMMAND_CHECK_ORDER``: steps 1 to 8
as above with one step more, and three steps in the transaction:

  6a command_authorization 403  this principal may not send ``resume`` (D-43, D-35)
  9 resource         404  unknown goal or another tenant's goal, one identical body
  10 row_version     409  ``version_conflict``, before
  11 transition      409  ``invalid_transition``

Every refusal from step 4 on is written to ``audit_log`` in its own transaction BEFORE the answer is
sent; if that write fails the answer is 503, never an unrecorded refusal (D-36). Replays, 401, 500
and 503 have no audit record.

``GET /v1/goals/{id}/events`` (S02): 401 -> 403 -> 429 -> 422 (id, limit, cursor; all listed) ->
404 -> 422 (cursor beyond the last event) -> 200 ``GoalEventPageV1``.
"""

from __future__ import annotations

import hashlib
import logging
import time
import traceback
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from revenueos_contracts import (
    GOAL_COMMANDS_ROUTE,
    GOAL_EVENTS_ROUTE,
    REFUSAL_ERROR_CODES,
    CommandRefusalReason,
    ErrorCode,
    GoalCommand,
    GoalCreateV1,
    GoalReadV1,
    PausedBudgetAlert,
    build_goal_event_page,
    request_fingerprint,
)
from revenueos_usage import WindowClosed

from . import metrics
from .audit import CommandAttempt, Refusal
from .capabilities import (
    GOAL_CREATE,
    GOAL_EVENTS_READ,
    GOAL_READ,
    command_route_refusal,
    has_capability,
    resume_refusal,
)
from .errors import ApiError, error_body, error_headers
from .http_checks import (
    check_declared_length,
    check_media_type,
    command_named_in,
    cursor_beyond_end_error,
    goal_id_or_none,
    idempotency_key_from,
    parse_body,
    parse_goal_id,
    read_body_capped,
    validate_command,
    validate_events_query,
    validate_goal,
)
from .store import (
    CommandDone,
    CommandReplayed,
    Conflict,
    Created,
    CreateOutcome,
    DependencyUnavailable,
    EventSlice,
    ExecuteOutcome,
    Replayed,
    StoredRequest,
    TenantNotActive,
    TenantUnknown,
    classify_db_error,
    decide_existing,
    decide_existing_command,
)
from .tokens import AuthenticationError, Principal, TokenVerifierConfig, principal_from_authorization

__all__ = ["GOALS_ROUTE", "GOAL_ROUTE", "Runtime", "create_app"]

GOALS_ROUTE = "/v1/goals"
GOAL_ROUTE = "/v1/goals/{goal_id}"
JSON = "application/json"

access_log = logging.getLogger("revenueos_api.access")
error_log = logging.getLogger("revenueos_api.error")


class Store(Protocol):
    def ping(self) -> None: ...
    def tenant_status(self, tenant_id: uuid.UUID) -> str | None: ...
    def closed_spend_window(self, tenant_id: uuid.UUID) -> WindowClosed | None: ...
    def lookup_request(self, *, tenant_id: uuid.UUID, idempotency_key: str) -> StoredRequest | None: ...
    def read_goal(self, *, tenant_id: uuid.UUID, goal_id: uuid.UUID) -> GoalReadV1 | None: ...
    def create_goal(
        self,
        *,
        principal: Principal,
        idempotency_key: str,
        fingerprint: str,
        goal: GoalCreateV1,
        request_id: str,
        correlation_id: uuid.UUID,
    ) -> CreateOutcome: ...
    def execute_command(
        self, attempt: CommandAttempt, *, idempotency_key: str, fingerprint: str
    ) -> ExecuteOutcome: ...
    def record_refusal(self, attempt: CommandAttempt, refusal: Refusal) -> None: ...
    def read_events(
        self, *, tenant_id: uuid.UUID, goal_id: uuid.UUID, limit: int, after: int
    ) -> EventSlice | None: ...


class LimitHook(Protocol):  # revenueos_api.fault_inject.FaultHook (test profile only)
    def forced_limit(self) -> str | None: ...


class RequestFaultHook(Protocol):  # revenueos_api.fault_inject.FaultHook (test profile only, Q-99 (SRQ-2))
    def in_request(self) -> None: ...


class _CommandRefused(Exception):
    """A refusal of the command route from step 4 on. Audited, then answered (D-36)."""

    def __init__(self, refusal: Refusal, *, details: dict[str, Any] | None = None) -> None:
        self.refusal = refusal
        self.error = ApiError(REFUSAL_ERROR_CODES[refusal.reason], reason=refusal.reason.value, details=details)
        super().__init__(refusal.reason.value)


@dataclass
class Runtime:
    """Everything a request needs; built by ``bootstrap.build_runtime`` (or a unit test)."""

    store: Store
    verifier: TokenVerifierConfig
    clock: Callable[[], float] = time.time
    limit_hook: LimitHook | None = None
    request_hook: RequestFaultHook | None = None
    on_shutdown: Callable[[], None] | None = None


def _state_log(request: Request) -> dict[str, Any]:
    log: dict[str, Any] = request.scope.setdefault("state", {}).setdefault("log", {})
    return log


def _request_id(scope: Scope) -> str:
    return str(scope.get("state", {}).get("request_id", "req-unknown"))


def _json(status: int, body: bytes, headers: dict[str, str] | None = None) -> Response:
    return Response(content=body, status_code=status, media_type=JSON, headers=headers)


def _error_response(scope: Scope, err: ApiError) -> Response:
    headers = {**error_headers(err.code), **err.headers}
    body = error_body(err.code, _request_id(scope), message=err.message, details=err.details)
    return _json(err.status, body, headers)


_ACCESS_FIELDS = (
    "error_code",
    "reason",
    "limit_kind",
    "auth_reason",
    "tenant_id",
    "principal_sub",
    "goal_id",
    "event_id",
    "outcome",
    "idempotency_key_sha256_16",
    "exc_type",
    "sqlstate",
)


class RequestContextMiddleware:
    """Pure ASGI: request id, uniform headers, catch-all 500/503, one JSON access record.

    The request id is generated here, never taken from the client (no log injection).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = "req-" + uuid.uuid4().hex
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        log: dict[str, Any] = state.setdefault("log", {})
        started = time.monotonic()
        sent: dict[str, Any] = {}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
                drop = {b"server", b"x-request-id", b"cache-control", b"x-powered-by", b"x-content-type-options"}
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() not in drop]
                headers += [
                    (b"x-request-id", request_id.encode("ascii")),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ]
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except ClientDisconnect:
            log.setdefault("reason", "client_disconnect")  # nobody to answer
        except Exception as exc:  # noqa: BLE001 - last line of defence: never a stack trace to the client
            reason = exc.reason if isinstance(exc, DependencyUnavailable) else classify_db_error(exc)
            code = ErrorCode.DEPENDENCY_UNAVAILABLE if reason else ErrorCode.INTERNAL_ERROR
            log["error_code"] = code.value
            log.setdefault("reason", reason or "unhandled_exception")
            log["exc_type"] = type(exc).__name__
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            if sqlstate:
                log["sqlstate"] = sqlstate
            error_log.error(
                "request failed",
                extra={
                    "event": "request_exception",
                    "request_id": request_id,
                    "exc_type": type(exc).__name__,
                    # Source locations only; never the exception message (it may hold SQL parameters).
                    "stack": " | ".join(
                        f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno}:{f.name}"
                        for f in traceback.extract_tb(exc.__traceback__)[-6:]
                    ),
                },
            )
            if "status" not in sent:
                response = _json(
                    500 if code is ErrorCode.INTERNAL_ERROR else 503, error_body(code, request_id), error_headers(code)
                )
                await response(scope, receive, send_wrapper)
        finally:
            record: dict[str, Any] = {
                "event": "request",
                "request_id": request_id,
                "method": str(scope.get("method", ""))[:16],
                "route": log.get("route", "unmatched"),
                "status": sent.get("status", 0),
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
            }
            for name in _ACCESS_FIELDS:
                if name in log:
                    record[name] = log[name]
            access_log.info("request", extra=record)


def create_app(runtime: Runtime) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        if runtime.on_shutdown is not None:
            runtime.on_shutdown()

    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        swagger_ui_oauth2_redirect_url=None,
        redirect_slashes=False,
        lifespan=lifespan,
    )
    store = runtime.store

    # -- error mapping ---------------------------------------------------------------------
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> Response:
        log = _state_log(request)
        log["error_code"] = exc.code.value
        log.setdefault("reason", exc.reason)
        return _error_response(request.scope, exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
        log = _state_log(request)
        allow = (exc.headers or {}).get("Allow") or (exc.headers or {}).get("allow")
        if exc.status_code == 405 and allow:
            # Raised by the router (Match.PARTIAL) before the endpoint runs: no body byte read.
            err = ApiError(ErrorCode.METHOD_NOT_ALLOWED, reason="method_not_allowed", headers={"Allow": allow})
        elif exc.status_code == 404:
            err = ApiError(ErrorCode.NOT_FOUND, reason="route_not_found")
        else:  # nothing else is raised by the router (a 405 without Allow included): fail closed
            err = ApiError(ErrorCode.INTERNAL_ERROR, reason=f"http_{exc.status_code}")
        log["error_code"] = err.code.value
        log["reason"] = err.reason
        return _error_response(request.scope, err)

    # -- shared steps ----------------------------------------------------------------------
    def _authenticate(request: Request) -> Principal:  # step 3 (token part)
        log = _state_log(request)
        try:
            principal = principal_from_authorization(
                request.headers.getlist("authorization"), now=int(runtime.clock()), config=runtime.verifier
            )
        except AuthenticationError as exc:
            log["auth_reason"] = exc.reason
            raise ApiError(ErrorCode.UNAUTHENTICATED, reason="authentication_failed") from None
        log["tenant_id"] = str(principal.tenant_id)
        log["principal_sub"] = principal.sub
        return principal

    async def _known_tenant_status(request: Request, principal: Principal) -> str:
        """Step 3 (tenant existence part). Read from the DB every time (no cache)."""
        try:
            status = await run_in_threadpool(store.tenant_status, principal.tenant_id)
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None
        if status is None:
            # Same 401 body as a bad signature; the reason is server-side only (D-04).
            _state_log(request)["auth_reason"] = "unknown_tenant"
            raise ApiError(ErrorCode.UNAUTHENTICATED, reason="authentication_failed")
        return status

    async def _tenant_then_capability(request: Request, principal: Principal, capability: str) -> None:
        """Step 3 (tenant existence part) and step 4."""
        if await _known_tenant_status(request, principal) != "active":
            raise ApiError(ErrorCode.FORBIDDEN, reason="tenant_not_active")
        if not has_capability(principal.roles, capability):
            raise ApiError(ErrorCode.FORBIDDEN, reason=f"capability_missing:{capability}")

    def _rate_and_spend(*, new_goal: bool) -> None:
        """Step 5, forced by the test-profile fault hook only, so QA can exercise the 429 rows. There
        is no rate limiter yet; the real spend check is ``_spend_window_open``."""
        forced = runtime.limit_hook.forced_limit() if runtime.limit_hook is not None else None
        if forced == "rate_limited":
            raise ApiError(ErrorCode.RATE_LIMITED, reason="forced_rate_limited")
        if forced == "spend_cap_reached" and new_goal:
            raise ApiError(ErrorCode.SPEND_CAP_REACHED, reason="forced_spend_cap_reached")

    async def _spend_window_open(request: Request, principal: Principal) -> None:
        """Step 5, new goals only (S04_PLANNER_DESIGN.md §10). Which window is closed goes to the log alone."""
        log = _state_log(request)
        try:
            closed = await run_in_threadpool(store.closed_spend_window, principal.tenant_id)
        except DependencyUnavailable as exc:
            if exc.__cause__ is not None:
                log["exc_type"] = type(exc.__cause__).__name__
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None
        if closed is not None:
            log["limit_kind"] = closed.limit_kind
            raise ApiError(
                ErrorCode.SPEND_CAP_REACHED,
                reason="spend_cap_reached",
                headers={"Retry-After": str(closed.retry_after_seconds)},
            )

    def _accepted(log: dict[str, Any], outcome: Created | Replayed, label: str) -> Response:
        log["outcome"] = label
        log["goal_id"] = str(outcome.accepted.goal_id)
        log["event_id"] = str(outcome.accepted.event_id)
        return _json(202, outcome.accepted.model_dump_json().encode("utf-8"))

    def _alert(attempt: CommandAttempt, alert: PausedBudgetAlert | None) -> None:
        """A corrupt stored status is reported whatever the outcome was, an allowed cancel included."""
        if alert is not None:
            error_log.warning(
                "goal command alert",
                extra={
                    "event": "goal_command_alert",
                    "alert": alert.value,
                    "request_id": attempt.request_id,
                    "tenant_id": str(attempt.principal.tenant_id),
                    "goal_id": str(attempt.goal_id),
                },
            )

    async def _audit_refusal(request: Request, attempt: CommandAttempt, refusal: Refusal) -> None:
        """Runs after the command's transaction has ended and before the answer is sent."""
        try:
            await run_in_threadpool(store.record_refusal, attempt, refusal)
        except Exception as exc:  # noqa: BLE001 - whatever went wrong, the refusal is not recorded
            log = _state_log(request)
            log["exc_type"] = type(exc).__name__
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            if sqlstate:
                log["sqlstate"] = sqlstate
            metrics.count(metrics.COMMAND_AUDIT_WRITE_FAILED, request_id=attempt.request_id)
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason="command_audit_unavailable") from None

    def _command_ok(log: dict[str, Any], outcome: CommandDone | CommandReplayed, label: str) -> Response:
        result = outcome.result
        log["outcome"] = label
        log["goal_id"] = str(result.goal_id)
        if result.event_id is not None:
            log["event_id"] = str(result.event_id)
        return _json(200, result.model_dump_json().encode("utf-8"))

    def _request_fault() -> None:
        """Test profile only (Q-99 (SRQ-2)): ``REVENUEOS_FAULT_INJECT=unhandled_exception`` raises a plain
        unexpected exception here. Nothing catches it but ``RequestContextMiddleware`` (-> 500)."""
        if runtime.request_hook is not None:
            runtime.request_hook.in_request()

    # -- routes ----------------------------------------------------------------------------
    @app.get("/health/live")
    async def health_live(request: Request) -> Response:
        _state_log(request)["route"] = "/health/live"
        return _json(200, b'{"status":"live"}')

    @app.get("/health/ready")
    async def health_ready(request: Request) -> Response:
        _state_log(request)["route"] = "/health/ready"
        try:
            await run_in_threadpool(store.ping)
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=f"not_ready:{exc.reason}") from None
        return _json(200, b'{"status":"ready"}')

    @app.post(GOALS_ROUTE)
    async def post_goal(request: Request) -> Response:
        log = _state_log(request)
        log["route"] = GOALS_ROUTE
        _request_fault()
        headers = request.headers
        # 1 body_size (413): count bytes while streaming; a declared over-limit length fails fast.
        check_declared_length(headers.getlist("content-length"))
        raw = await read_body_capped(request.stream())
        # 2 content_type (415)
        check_media_type(headers.getlist("content-type"), headers.getlist("content-encoding"))
        # 3 authn (401) and 4 tenant status, then capability (403)
        principal = _authenticate(request)
        await _tenant_then_capability(request, principal, GOAL_CREATE)
        # 5 rate_and_spend (429)
        _rate_and_spend(new_goal=True)
        await _spend_window_open(request, principal)
        # 6 parse_canonical (422): strict I-JSON + number rule, then the Idempotency-Key syntax
        body = parse_body(raw)
        key = idempotency_key_from(headers.getlist("idempotency-key"))
        log["idempotency_key_sha256_16"] = hashlib.sha256(key.encode("ascii")).hexdigest()[:16]
        # 7 idempotency (409 or replay): read-only; nothing is reserved before validation
        fingerprint = request_fingerprint("POST", GOALS_ROUTE, body)
        try:
            stored = await run_in_threadpool(
                lambda: store.lookup_request(tenant_id=principal.tenant_id, idempotency_key=key)
            )
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None
        if stored is not None:
            decided = decide_existing(stored, principal_sub=principal.sub, fingerprint=fingerprint)
            if isinstance(decided, Conflict):
                # One identical body for "other principal" and "other fingerprint" (D-01).
                raise ApiError(ErrorCode.IDEMPOTENCY_KEY_CONFLICT, reason="idempotency_key_conflict")
            return _accepted(log, decided, "replayed")
        # 8 validation (422): every field error listed; unsupported_goal_type wins
        goal = validate_goal(body, now=datetime.fromtimestamp(runtime.clock(), UTC))
        # 9 one transaction (D-09)
        try:
            outcome = await run_in_threadpool(
                lambda: store.create_goal(
                    principal=principal,
                    idempotency_key=key,
                    fingerprint=fingerprint,
                    goal=goal,
                    request_id=_request_id(request.scope),
                    correlation_id=uuid.uuid4(),
                )
            )
        except TenantUnknown:
            log["auth_reason"] = "unknown_tenant"
            raise ApiError(ErrorCode.UNAUTHENTICATED, reason="authentication_failed") from None
        except TenantNotActive:
            raise ApiError(ErrorCode.FORBIDDEN, reason="tenant_not_active") from None
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None
        if isinstance(outcome, Conflict):
            raise ApiError(ErrorCode.IDEMPOTENCY_KEY_CONFLICT, reason="idempotency_key_conflict")
        return _accepted(log, outcome, "created" if isinstance(outcome, Created) else "replayed_race")

    @app.get(GOAL_ROUTE)
    async def get_goal(request: Request) -> Response:
        log = _state_log(request)
        log["route"] = GOAL_ROUTE
        _request_fault()
        principal = _authenticate(request)
        await _tenant_then_capability(request, principal, GOAL_READ)
        _rate_and_spend(new_goal=False)
        goal_id = parse_goal_id(request.path_params["goal_id"])
        try:
            goal = await run_in_threadpool(lambda: store.read_goal(tenant_id=principal.tenant_id, goal_id=goal_id))
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None
        if goal is None:
            # Missing and other-tenant are indistinguishable: same query, same body (A-01).
            raise ApiError(ErrorCode.NOT_FOUND, reason="goal_not_found")
        log["goal_id"] = str(goal.goal_id)
        return _json(200, goal.model_dump_json().encode("utf-8"))

    # -- S02: commands ---------------------------------------------------------------------
    async def _run_command(
        request: Request, raw: bytes, raw_goal_id: str, tenant_status: str, attempt: CommandAttempt
    ) -> Response:
        """Steps 4 to 11. Raises ``_CommandRefused`` for every refusal, and fills ``attempt`` with
        what each step has established."""
        log = _state_log(request)
        principal = attempt.principal

        def refuse(reason: CommandRefusalReason, cause: ApiError | None = None) -> _CommandRefused:
            return _CommandRefused(Refusal(reason), details=None if cause is None else cause.details)

        # 4 tenant status, then agent, then capability (403)
        if tenant_status != "active":
            raise refuse(CommandRefusalReason.TENANT_NOT_ACTIVE)
        not_permitted = command_route_refusal(principal.roles)
        if not_permitted is not None:
            raise refuse(not_permitted)
        # 5 rate_and_spend (429, reserved): never spend_cap_reached, which is for new goals
        try:
            _rate_and_spend(new_goal=False)
        except ApiError as exc:
            raise refuse(CommandRefusalReason.RATE_LIMITED, exc) from None
        # 6 parse_canonical (422): the body, then the Idempotency-Key
        try:
            body = parse_body(raw)
        except ApiError as exc:
            raise refuse(CommandRefusalReason.BODY_INVALID, exc) from None
        attempt.command = command_named_in(body)
        try:
            key = idempotency_key_from(request.headers.getlist("idempotency-key"))
        except ApiError as exc:
            raise refuse(CommandRefusalReason.IDEMPOTENCY_KEY_INVALID, exc) from None
        log["idempotency_key_sha256_16"] = hashlib.sha256(key.encode("ascii")).hexdigest()[:16]
        # 6a command_authorization (403): before the lookup, so no stored resume answer can leak
        if attempt.command is GoalCommand.RESUME:
            not_permitted = resume_refusal(principal.roles)
            if not_permitted is not None:
                raise refuse(not_permitted)
        # 7 idempotency (409 or replay): read-only
        stored = await run_in_threadpool(
            lambda: store.lookup_request(tenant_id=principal.tenant_id, idempotency_key=key)
        )
        # The goal id is part of the fingerprint (D-44). Without a valid one nothing is computed.
        fingerprint = (
            None
            if attempt.goal_id is None
            else request_fingerprint("POST", GOAL_COMMANDS_ROUTE, body, {"goal_id": attempt.goal_id})
        )
        if stored is not None:
            if fingerprint is None:
                raise refuse(CommandRefusalReason.IDEMPOTENCY_KEY_CONFLICT)
            decided = decide_existing_command(stored, principal_sub=principal.sub, fingerprint=fingerprint)
            if isinstance(decided, Conflict):
                raise refuse(CommandRefusalReason.IDEMPOTENCY_KEY_CONFLICT)
            return _command_ok(log, decided, "replayed")
        # 8 validation (422): path id and body, every error listed
        try:
            attempt.request = validate_command(raw_goal_id, body)
        except ApiError as exc:
            raise refuse(CommandRefusalReason.VALIDATION_FAILED, exc) from None
        if fingerprint is None:
            raise RuntimeError("validation passed without a goal id")
        # 9 resource (404), 10 row_version (409), 11 transition (409), and the write: one transaction
        try:
            outcome = await run_in_threadpool(
                lambda: store.execute_command(attempt, idempotency_key=key, fingerprint=fingerprint)
            )
        except TenantNotActive:  # suspended after step 4
            raise refuse(CommandRefusalReason.TENANT_NOT_ACTIVE) from None
        except TenantUnknown:
            log["auth_reason"] = "unknown_tenant"
            raise ApiError(ErrorCode.UNAUTHENTICATED, reason="authentication_failed") from None
        if isinstance(outcome, Refusal):
            raise _CommandRefused(outcome)
        if isinstance(outcome, CommandReplayed):
            return _command_ok(log, outcome, "replayed_race")
        _alert(attempt, outcome.alert)
        return _command_ok(log, outcome, "no_change" if outcome.result.event_id is None else "applied")

    @app.post(GOAL_COMMANDS_ROUTE)
    async def post_goal_command(request: Request) -> Response:
        _state_log(request)["route"] = GOAL_COMMANDS_ROUTE
        _request_fault()
        headers = request.headers
        # 1 body_size (413), 2 content_type (415), 3 authn (401): not audited, there is no actor yet
        check_declared_length(headers.getlist("content-length"))
        raw = await read_body_capped(request.stream())
        check_media_type(headers.getlist("content-type"), headers.getlist("content-encoding"))
        principal = _authenticate(request)
        tenant_status = await _known_tenant_status(request, principal)
        raw_goal_id = request.path_params["goal_id"]
        attempt = CommandAttempt(
            principal=principal,
            request_id=_request_id(request.scope),
            correlation_id=uuid.uuid4(),  # one per request: shared by the event and the audit record
            goal_id=goal_id_or_none(raw_goal_id),
        )
        try:
            return await _run_command(request, raw, raw_goal_id, tenant_status, attempt)
        except _CommandRefused as refused:
            _alert(attempt, refused.refusal.alert)
            await _audit_refusal(request, attempt, refused.refusal)
            raise refused.error from None
        except DependencyUnavailable as exc:  # not a refusal: the server did not decide
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None

    @app.get(GOAL_EVENTS_ROUTE)
    async def get_goal_events(request: Request) -> Response:
        log = _state_log(request)
        log["route"] = GOAL_EVENTS_ROUTE
        _request_fault()
        principal = _authenticate(request)
        await _tenant_then_capability(request, principal, GOAL_EVENTS_READ)
        _rate_and_spend(new_goal=False)
        goal_id, query = validate_events_query(request.path_params["goal_id"], request.query_params.multi_items())
        try:
            found = await run_in_threadpool(
                lambda: store.read_events(
                    tenant_id=principal.tenant_id, goal_id=goal_id, limit=query.limit, after=query.after
                )
            )
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None
        if found is None:
            raise ApiError(ErrorCode.NOT_FOUND, reason="goal_not_found")
        log["goal_id"] = str(goal_id)
        if found.beyond_end:
            raise cursor_beyond_end_error()
        page = build_goal_event_page(goal_id, found.envelopes, after=query.after, has_more=found.has_more)
        return _json(200, page.model_dump_json().encode("utf-8"))

    app.add_middleware(RequestContextMiddleware)
    return app
