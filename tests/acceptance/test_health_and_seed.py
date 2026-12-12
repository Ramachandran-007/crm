"""ACC-060..ACC-070: liveness/readiness and synthetic-only seed data.

Blueprint §10.1 (/health/live, /health/ready), §19.3 item 6, §19.4 row "Seed records".
"""

from __future__ import annotations

import pytest

from revenueos_testlib import EMAIL_RE, SYNTHETIC_EMAIL_DOMAINS, Api, Db, body_json

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance]


def test_acc060_liveness_needs_no_auth_and_leaks_nothing(api_anon: Api, env) -> None:
    """ACC-060: GET /health/live -> 200 without credentials; no secrets/DSN in body."""
    resp = api_anon.get("/health/live")
    assert resp.status_code == 200, resp.text[:300]
    text = resp.text.lower()
    for needle in ("postgres://", "postgresql://", "password", "secret", env.token_a.lower()):
        assert needle not in text


def test_acc061_readiness_reports_ready_with_db_up(api_a: Api, env) -> None:
    """ACC-061: GET /health/ready -> 200 while PostgreSQL is reachable; no DSN/credentials in body."""
    resp = api_a.get("/health/ready")
    assert resp.status_code == 200, resp.text[:300]
    text = resp.text.lower()
    assert "postgresql://" not in text and "postgres://" not in text and "password" not in text


def test_acc062_error_responses_carry_request_id(api_anon: Api) -> None:
    """ACC-062: request_id present on errors so failures are traceable (blueprint §10.2 trace id)."""
    resp = api_anon.get_goal("00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 401
    assert body_json(resp)["request_id"]


@pytest.mark.security
def test_acc070_seed_tenants_are_synthetic(db: Db) -> None:
    """ACC-070: every email-like value in seeded tenant (and tenant_users) rows uses a reserved domain."""
    rows = db.tenant_rows()
    assert len(rows) >= 2, "expected at least two synthetic seed tenants (A and B)"
    if db.table_exists("tenant_users"):
        rows += [r[0] for r in db.query("SELECT row_to_json(r) FROM tenant_users r")]
    offenders = [
        e for r in rows for e in EMAIL_RE.findall(str(r)) if not SYNTHETIC_EMAIL_DOMAINS.search(e)
    ]
    assert not offenders, f"non-synthetic email-like values in seed data: {offenders[:5]}"
