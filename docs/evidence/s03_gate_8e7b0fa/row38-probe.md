# S03-SEC-38: the S02 relay cannot run after 0004 (one-time probe)

**Result: PASS.** The relay of `86fc247` against a database at 0004 ends with exit 3 and `role differs from the catalog`, and changes nothing. The same relay on the same rows at 0003 works.

**When.** On 2026-12-27 at 12:43 to 12:44 UTC, by QA. Two earlier runs on 2026-12-26, before the commit, gave the same result.

**On which content.**

- Commit under test: `8e7b0fa2150596494c85ae11b7c3264edd80a25b`, a fresh clone with no changed or untracked file. The migrations, the operator steps, the fixtures and the libraries (`make bootstrap` from its `uv.lock`) all come from this clone. The program checks that the migrations are loaded from it.
- sha256 of its `0004_s03_operations.py`: `d913569c526487dd15d6017676ed85c213906cec3fc3633e775300e52e791f3a`, the hash that `tests/ci/check_migrations.py` pins.
- Old relay: `apps/workers`, `packages/persistence` and `packages/contracts` from `git archive` of `86fc247bcb0d17b32d7f7fc068edae6632b182bd`. The program checks that Python really loads these three packages from there. The libraries are those of the commit under test.
- Control: the same old relay on the same rows at revision 0003 works. So the refusal comes from the schema and the rights of 0004.

Throwaway PostgreSQL cluster of its own, synthetic rows only, no Temporal call.

Row 38 asks for a one-time probe (list v1.7). The permanent rule is the relay's own catalog check, tested in `gate-fi-base`.

## Command

`row38.py` is the program below. `<clone>` is the clone of the commit under test, the working directory of these commands. The connection strings come from the environment of the stack and are never printed.

```
make bootstrap
FI="tests/fixtures/fi_stack.sh --project revenueos-fi-row38 --pg-port 57461 --api-port 57462 --faulty-port 57463"
$FI up
REPO_UNDER_TEST=<clone> $FI run -- tests/.venv/bin/python row38.py
$FI down
```

Exit code of the program: 0. Its stderr was empty. The stack was removed afterwards (0 containers, no volume left).

## Output

```
time: 2026-12-27 12:43:49 UTC
commit under test (schema, operator steps, fixtures, libraries): 8e7b0fa2150596494c85ae11b7c3264edd80a25b
changed or untracked files in it: 0
commit of the old relay: 86fc247bcb0d17b32d7f7fc068edae6632b182bd

== the old relay at 0004
revision of the database: 0004
$ revenueos-relay --once   (the three packages from 86fc247)
exit code: 3
stderr: profile_safety_refused:db_role
stdout:
{"ts":"2026-12-27T12:44:06.862+00:00","level":"ERROR","logger":"revenueos_workers.startup","msg":"role differs from the catalog","event":"startup_check","check":"db_role","count":3}
queue before (id, attempts, published, claimed, quarantined, last error): [['67f0bc4a-ee9d-4024-90b5-bb30296e08c5', '0', 'f', 'f', 'f', '-'], ['79dfbaea-63fa-4779-b9df-c7a4ed27795c', '0', 'f', 'f', 'f', '-'], ['7ed82003-071f-44e9-b724-e2315deab995', '0', 'f', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['0', '4dd02793ffe937361ed3de7b9f4f6dad', 'd2260e9b9eee72df1453722b7c15a741']]
queue after (id, attempts, published, claimed, quarantined, last error): [['67f0bc4a-ee9d-4024-90b5-bb30296e08c5', '0', 'f', 'f', 'f', '-'], ['79dfbaea-63fa-4779-b9df-c7a4ed27795c', '0', 'f', 'f', 'f', '-'], ['7ed82003-071f-44e9-b724-e2315deab995', '0', 'f', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['0', '4dd02793ffe937361ed3de7b9f4f6dad', 'd2260e9b9eee72df1453722b7c15a741']]
nothing changed: True

== control: the old relay at 0003
revision of the database: 0003_s02_events
$ revenueos-relay --once   (the three packages from 86fc247)
exit code: 0
stderr: (empty)
stdout:
{"ts":"2026-12-27T12:44:08.973+00:00","level":"INFO","logger":"revenueos_workers.process","msg":"relay started","event":"startup","mode":"once","profile":"test","batch":5,"per_tenant":3,"lease_ms":60000,"max_attempts":8}
{"ts":"2026-12-27T12:44:08.980+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"reconciliation finished","event":"reconciliation","count":0}
{"ts":"2026-12-27T12:44:08.992+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"delivery state changed","event":"delivery","outcome":"acknowledged","event_id":"79dfbaea-63fa-4779-b9df-c7a4ed27795c","tenant_id":"5ec02000-0000-4000-8000-00000000000a","attempts":1}
{"ts":"2026-12-27T12:44:08.997+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"delivery state changed","event":"delivery","outcome":"acknowledged","event_id":"7ed82003-071f-44e9-b724-e2315deab995","tenant_id":"5ec02000-0000-4000-8000-00000000000b","attempts":1}
{"ts":"2026-12-27T12:44:09.003+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"delivery state changed","event":"delivery","outcome":"acknowledged","event_id":"67f0bc4a-ee9d-4024-90b5-bb30296e08c5","tenant_id":"5ec02000-0000-4000-8000-00000000000a","attempts":1}
{"ts":"2026-12-27T12:44:09.018+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"reconciliation finished","event":"reconciliation","count":0}
{"ts":"2026-12-27T12:44:09.020+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"run finished","event":"run_once","count":0,"outcome":"0"}
queue before (id, attempts, published, claimed, quarantined, last error): [['67f0bc4a-ee9d-4024-90b5-bb30296e08c5', '0', 'f', 'f', 'f', '-'], ['79dfbaea-63fa-4779-b9df-c7a4ed27795c', '0', 'f', 'f', 'f', '-'], ['7ed82003-071f-44e9-b724-e2315deab995', '0', 'f', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['0', '4dd02793ffe937361ed3de7b9f4f6dad', 'd2260e9b9eee72df1453722b7c15a741']]
queue after (id, attempts, published, claimed, quarantined, last error): [['67f0bc4a-ee9d-4024-90b5-bb30296e08c5', '1', 't', 'f', 'f', '-'], ['79dfbaea-63fa-4779-b9df-c7a4ed27795c', '1', 't', 'f', 'f', '-'], ['7ed82003-071f-44e9-b724-e2315deab995', '1', 't', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['3', '4dd02793ffe937361ed3de7b9f4f6dad', 'd2260e9b9eee72df1453722b7c15a741']]
nothing changed: False

RESULT: PASS
```

## row38.py

```python
"""S03-SEC-38, one-time probe: the relay as S02 was signed (commit 86fc247, its three packages) against a database at 0004.
Control: the same old relay against a database at 0003, where it must work. Synthetic data on a throwaway cluster only."""
import os, subprocess, sys, tarfile, tempfile
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

ROOT = Path(os.environ["REPO_UNDER_TEST"])  # a clone that is checked out at the commit under test
sys.path.insert(0, str(ROOT / "tests"))
from security._relay import Bench
from security._scratch import TA, scratch_cluster
from security._temporal import Temporal

COMMIT = "86fc247"
QUEUE = ("SELECT id, attempts, published_at IS NOT NULL, claimed_until IS NOT NULL, quarantined_at IS NOT NULL, coalesce(last_error_code, '-') "
         "FROM outbox_events ORDER BY id")
REST = ("SELECT (SELECT count(*) FROM consumer_inbox), (SELECT md5(string_agg(g::text, '|' ORDER BY g.id)) FROM goals g), "
        "(SELECT md5(string_agg(d::text, '|' ORDER BY d.id)) FROM domain_events d)")
git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, check=True).stdout
print("time:", datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"))
print("commit under test (schema, operator steps, fixtures, libraries):", git("rev-parse", "HEAD").decode().strip())
print("changed or untracked files in it:", len(git("status", "--porcelain").splitlines()))
print("commit of the old relay:", git("rev-parse", COMMIT).decode().strip())
home = subprocess.run([str(ROOT / ".venv/bin/python"), "-c", "import revenueos_persistence as p; print(p.__file__)"], capture_output=True, text=True).stdout
assert home.startswith(f"{ROOT}/packages/persistence/src/"), home  # the migrations are those of the commit under test

def probe(what, bench, old):
    db = bench.db
    env = bench.environment({"REVENUEOS_RELAY_DATABASE_URL": bench.dsn["relay"], "REVENUEOS_APP_DATABASE_URL": bench.dsn["app"]}, {"PYTHONPATH": old})
    where = subprocess.run([str(ROOT / ".venv/bin/python"), "-c", "import revenueos_workers, revenueos_persistence, revenueos_contracts as c; "
                            "print(revenueos_workers.__file__, revenueos_persistence.__file__, c.__file__)"], env=env, capture_output=True, text=True).stdout
    assert where.count(old.split("/apps")[0]) == 3, where
    look = lambda: (db.sql(QUEUE), db.sql(REST))
    before = look()
    p = subprocess.run([str(ROOT / ".venv/bin/revenueos-relay"), "--once"], env=env, capture_output=True, text=True, timeout=60)
    after = look()
    assert not any(s in p.stdout + p.stderr for s in bench.secrets)
    print(f"\n== {what}\nrevision of the database: {db.version()}\n$ revenueos-relay --once   (the three packages from {COMMIT})")
    print(f"exit code: {p.returncode}\nstderr: {p.stderr.strip() or '(empty)'}\nstdout:\n{p.stdout.strip()}")
    for name, (queue, rest) in (("before", before), ("after", after)):
        print(f"queue {name} (id, attempts, published, claimed, quarantined, last error): {queue}\n  receipts, md5 of goals, md5 of ledger: {rest}")
    print("nothing changed:", before == after)
    return p, before == after

with tempfile.TemporaryDirectory(prefix="qa-row38-") as d, scratch_cluster() as scratch:
    archive = git("archive", COMMIT, "apps/workers/src", "packages/persistence/src", "packages/contracts/src")
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        tar.extractall(d, filter="data")
    old = ":".join(f"{d}/{p}/src" for p in ("apps/workers", "packages/persistence", "packages/contracts"))
    db = scratch.new().make_s01()
    db.goal(TA, ledger=False)
    db.make_s02()
    for table in ("domain_events", "outbox_events"):  # what the API writes for a new goal
        db.sql(f"UPDATE {table} e SET payload = jsonb_build_object('goal_id', g.id, 'goal_type', g.goal_type, 'industry_pack', "
               "g.industry_pack, 'status', 'accepted', 'outbound_enabled', false) FROM goals g WHERE g.id = e.aggregate_id;")
    new = scratch.new(db.name).make_head()
    temporal = Temporal(scratch)
    p, same = probe("the old relay at 0004", Bench(scratch, new.name, temporal), old)
    c, kept = probe("control: the old relay at 0003", Bench(scratch, db.name, temporal), old)
ok = p.returncode == 3 and "profile_safety_refused:db_role" in p.stderr and "role differs from the catalog" in p.stdout and same and c.returncode == 0 and not kept
print("\nRESULT:", "PASS" if ok else "FAIL")
sys.exit(not ok)
```
