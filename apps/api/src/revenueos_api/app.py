"""FastAPI application (HTTP edge only). Business rules live in framework-free modules.

Routes: ``POST /v1/goals``, ``GET /v1/goals/{goal_id}``, ``GET /health/live``, ``GET /health/ready``.
Everything else: 404 ``not_found``; a wrong method on a known path: 405 with ErrorV1 code
``not_found`` and ``Allow`` (ADR-Q7). No docs/OpenAPI routes, no slash redirects.

D-04 check order for ``POST /v1/goals`` (docs/contracts/HTTP_ERRORS.md §2):
authn (401) -> tenant status from DB, uncached (401 unknown / 403 suspended) -> capability
``goal.create`` (403) -> declared Content-Length and capped read (413) -> media type (415) ->
``parse_json_strict`` (422) -> ``Idempotency-Key`` (422) -> ``GoalCreateV1`` + deadline window
(422) -> fingerprint -> one transaction (202 / replay 202 / 409 / 503).
"""

from __future__ import annotations

import hashlib
import logging
import time
import traceback
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from revenueos_contracts import CanonicalJsonError, ErrorCode, parse_json_strict, request_fingerprint

from .capabilities import GOAL_CREATE, GOAL_READ, has_capability
from .errors import METHOD_NOT_ALLOWED_MESSAGE, ApiError, error_body, error_headers
from .http_checks import (
    check_declared_length,
    check_media_type,
    idempotency_key_from,
    parse_goal_id,
    read_body_capped,
    validate_goal,
    validation_api_error,
)
from .store import (
    Conflict,
    Created,
    DependencyUnavailable,
    GoalStore,
    TenantNotActive,
    TenantUnknown,
    classify_db_error,
)
from .tokens import AuthenticationError, Principal, TokenVerifierConfig, principal_from_authorization

__all__ = ["Runtime", "create_app"]

GOALS_ROUTE = "/v1/goals"
GOAL_ROUTE = "/v1/goals/{goal_id}"
JSON = "application/json"

access_log = logging.getLogger("revenueos_api.access")
error_log = logging.getLogger("revenueos_api.error")


@dataclass
class Runtime:
    """Everything a request needs; built by ``bootstrap.build_runtime`` (or a unit test)."""

    store: GoalStore
    verifier: TokenVerifierConfig
    clock: Callable[[], float] = time.time
    on_shutdown: Callable[[], None] | None = None


def _state_log(request: Request) -> dict[str, Any]:
    return request.scope.setdefault("state", {}).setdefault("log", {})


def _request_id(scope: Scope) -> str:
    return scope.get("state", {}).get("request_id", "req-unknown")


def _json(status: int, body: bytes, headers: dict[str, str] | None = None) -> Response:
    return Response(content=body, status_code=status, media_type=JSON, headers=headers)


def _error_response(scope: Scope, err: ApiError) -> Response:
    headers = {**error_headers(err.code), **err.headers}
    body = error_body(err.code, _request_id(scope), message=err.message, details=err.details)
    return _json(err.status, body, headers)


class RequestContextMiddleware:
    """Pure ASGI: request id, uniform headers, catch-all 500/503, one JSON access record."""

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
                drop = {b"server", b"x-request-id", b"cache-control", b"x-powered-by"}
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
        except Exception as exc:  # noqa: BLE001 - last line of defence: never a stack trace to the client
            reason = classify_db_error(exc)
            if isinstance(exc, DependencyUnavailable):
                reason = exc.reason
            code = ErrorCode.DEPENDENCY_UNAVAILABLE if reason else ErrorCode.INTERNAL_ERROR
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
                err = ApiError(code, reason=log["reason"])
                response = _json(err.status, error_body(code, request_id), error_headers(code))
                await response(scope, receive, send_wrapper)
        finally:
            record = {
                "event": "request",
                "request_id": request_id,
                "method": scope.get("method", "")[:16],
                "route": log.get("route", "unmatched"),
                "status": sent.get("status", 0),
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
            }
            for name in (
                "error_code",
                "reason",
                "auth_reason",
                "tenant_id",
                "principal_sub",
                "goal_id",
                "event_id",
                "outcome",
                "idempotency_key_sha256_16",
                "exc_type",
                "sqlstate",
            ):
                if name in log:
                    record[name] = log[name]
            access_log.info("request", extra=record)


def create_app(runtime: Runtime) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # noqa: ANN202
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
        log.update(exc.log_fields)
        return _error_response(request.scope, exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
        log = _state_log(request)
        log["error_code"] = ErrorCode.NOT_FOUND.value
        if exc.status_code == 405:
            log["reason"] = "method_not_allowed"
            allow = (exc.headers or {}).get("Allow")
            err = ApiError(
                ErrorCode.NOT_FOUND,
                reason="method_not_allowed",
                status=405,
                message=METHOD_NOT_ALLOWED_MESSAGE,
                headers={"Allow": allow} if allow else None,
            )
            return _error_response(request.scope, err)
        log["reason"] = "route_not_found" if exc.status_code == 404 else f"http_{exc.status_code}"
        if exc.status_code != 404:
            err = ApiError(ErrorCode.INTERNAL_ERROR, reason=log["reason"])
        else:
            err = ApiError(ErrorCode.NOT_FOUND, reason="route_not_found")
        return _error_response(request.scope, err)

    # -- shared steps ----------------------------------------------------------------------
    def _authenticate(request: Request) -> Principal:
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

    async def _require_active_tenant(request: Request, principal: Principal) -> None:
        try:
            await run_in_threadpool(store.check_tenant_active, principal.tenant_id)
        except TenantUnknown:
            # Same 401 body as a bad signature; the reason is server-side only (D-04).
            _state_log(request)["auth_reason"] = "unknown_tenant"
            raise ApiError(ErrorCode.UNAUTHENTICATED, reason="authentication_failed") from None
        except TenantNotActive:
            raise ApiError(ErrorCode.FORBIDDEN, reason="tenant_not_active") from None
        except DependencyUnavailable as exc:
            raise ApiError(ErrorCode.DEPENDENCY_UNAVAILABLE, reason=exc.reason) from None

    def _require(principal: Principal, capability: str) -> None:
        if not has_capability(principal.roles, capability):
            raise ApiError(ErrorCode.FORBIDDEN, reason=f"capability_missing:{capability}")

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
        # 1-3: header-only checks and the tenant lookup; the body is not touched yet.
        principal = _authenticate(request)
        await _require_active_tenant(request, principal)
        _require(principal, GOAL_CREATE)
        # 4a: size at the edge, before any parse (D-21).
        check_declared_length(request.headers.getlist("content-length"))
        raw = await read_body_capped(request.stream())
        # 4b: media type, no content coding.
        check_media_type(request.headers.getlist("content-type"), request.headers.getlist("content-encoding"))
        # 4c: strict I-JSON (D-08).
        try:
            body = parse_json_strict(raw)
        except CanonicalJsonError as exc:
            raise validation_api_error(exc, reason="json_invalid") from None
        # 5a/5b: key, then contract validation. Nothing is persisted before this point.
        key = idempotency_key_from(request.headers.getlist("idempotency-key"))
        log["idempotency_key_sha256_16"] = hashlib.sha256(key.encode("ascii")).hexdigest()[:16]
        goal = validate_goal(body, now=datetime.fromtimestamp(runtime.clock(), UTC))
        # 6: fingerprint over the body as parsed (before defaults), then one transaction.
        fingerprint = request_fingerprint("POST", GOALS_ROUTE, body)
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
            # One identical body for "other principal" and "other fingerprint" (D-01).
            raise ApiError(ErrorCode.IDEMPOTENCY_KEY_CONFLICT, reason="idempotency_key_conflict")
        log["outcome"] = "created" if isinstance(outcome, Created) else "replayed"
        log["goal_id"] = str(outcome.accepted.goal_id)
        log["event_id"] = str(outcome.accepted.event_id)
        return _json(202, outcome.accepted.model_dump_json().encode("utf-8"))

    @app.get(GOAL_ROUTE)
    async def get_goal(request: Request) -> Response:
        log = _state_log(request)
        log["route"] = GOAL_ROUTE
        principal = _authenticate(request)
        await _require_active_tenant(request, principal)
        _require(principal, GOAL_READ)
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

    app.add_middleware(RequestContextMiddleware)
    return app
