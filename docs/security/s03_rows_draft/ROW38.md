**DRAFT — not evidence of a gate.**

# S03-SEC-38: the S02 relay cannot run after 0004 (one-time probe)

Run on 2026-12-26 at 08:35 UTC by QA. Throwaway PostgreSQL cluster of its own, synthetic rows only, no Temporal call.

- The code of the old relay (`apps/workers`, `packages/persistence`, `packages/contracts`) comes from `git archive 86fc247`. The probe checks that
  Python really loads these three packages from there. The libraries are those of today's `.venv`.
- Control: the same old relay on the same rows at revision 0003 works. So the refusal comes from the schema and the rights of 0004.

## Command

`row38.py` is the program below. The connection strings come from the environment of the stack and are never printed.

```
tests/fixtures/fi_stack.sh --project revenueos-fi-row38 up
tests/fixtures/fi_stack.sh --project revenueos-fi-row38 run -- tests/.venv/bin/python row38.py
tests/fixtures/fi_stack.sh --project revenueos-fi-row38 down
```

(The run below used the project `revenueos-fi-qat6` with ports of its own, and a wrapper that set the owner string once more, to the same value as `fi_stack.sh run`.)

## Output

```
commit of the old relay: 86fc247bcb0d17b32d7f7fc068edae6632b182bd

== the old relay at 0004
revision of the database: 0004
$ revenueos-relay --once   (the three packages from 86fc247)
exit code: 3
stderr: profile_safety_refused:db_role
stdout:
{"ts":"2026-12-26T08:35:18.949+00:00","level":"ERROR","logger":"revenueos_workers.startup","msg":"role differs from the catalog","event":"startup_check","check":"db_role","count":3}
queue before (id, attempts, published, claimed, quarantined, last error): [['682a1a1c-4271-4d08-82b1-20b8ba8cb75f', '0', 'f', 'f', 'f', '-'], ['7ec70d24-8892-46d8-ba40-c70a6b7f1078', '0', 'f', 'f', 'f', '-'], ['c4810eec-e59f-465c-8392-8b1a7af2698f', '0', 'f', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['0', 'd77c2b4f42530d590f317f68b431c2e2', 'a8ffad270e33b4858e80901298c84be8']]
queue after (id, attempts, published, claimed, quarantined, last error): [['682a1a1c-4271-4d08-82b1-20b8ba8cb75f', '0', 'f', 'f', 'f', '-'], ['7ec70d24-8892-46d8-ba40-c70a6b7f1078', '0', 'f', 'f', 'f', '-'], ['c4810eec-e59f-465c-8392-8b1a7af2698f', '0', 'f', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['0', 'd77c2b4f42530d590f317f68b431c2e2', 'a8ffad270e33b4858e80901298c84be8']]
nothing changed: True

== control: the old relay at 0003
revision of the database: 0003_s02_events
$ revenueos-relay --once   (the three packages from 86fc247)
exit code: 0
stderr: (empty)
stdout:
{"ts":"2026-12-26T08:35:20.657+00:00","level":"INFO","logger":"revenueos_workers.process","msg":"relay started","event":"startup","mode":"once","profile":"test","batch":5,"per_tenant":3,"lease_ms":60000,"max_attempts":8}
{"ts":"2026-12-26T08:35:20.663+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"reconciliation finished","event":"reconciliation","count":0}
{"ts":"2026-12-26T08:35:20.676+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"delivery state changed","event":"delivery","outcome":"acknowledged","event_id":"7ec70d24-8892-46d8-ba40-c70a6b7f1078","tenant_id":"5ec02000-0000-4000-8000-00000000000a","attempts":1}
{"ts":"2026-12-26T08:35:20.681+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"delivery state changed","event":"delivery","outcome":"acknowledged","event_id":"c4810eec-e59f-465c-8392-8b1a7af2698f","tenant_id":"5ec02000-0000-4000-8000-00000000000b","attempts":1}
{"ts":"2026-12-26T08:35:20.689+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"delivery state changed","event":"delivery","outcome":"acknowledged","event_id":"682a1a1c-4271-4d08-82b1-20b8ba8cb75f","tenant_id":"5ec02000-0000-4000-8000-00000000000a","attempts":1}
{"ts":"2026-12-26T08:35:20.704+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"reconciliation finished","event":"reconciliation","count":0}
{"ts":"2026-12-26T08:35:20.706+00:00","level":"INFO","logger":"revenueos_workers.relay","msg":"run finished","event":"run_once","count":0,"outcome":"0"}
queue before (id, attempts, published, claimed, quarantined, last error): [['682a1a1c-4271-4d08-82b1-20b8ba8cb75f', '0', 'f', 'f', 'f', '-'], ['7ec70d24-8892-46d8-ba40-c70a6b7f1078', '0', 'f', 'f', 'f', '-'], ['c4810eec-e59f-465c-8392-8b1a7af2698f', '0', 'f', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['0', 'd77c2b4f42530d590f317f68b431c2e2', 'a8ffad270e33b4858e80901298c84be8']]
queue after (id, attempts, published, claimed, quarantined, last error): [['682a1a1c-4271-4d08-82b1-20b8ba8cb75f', '1', 't', 'f', 'f', '-'], ['7ec70d24-8892-46d8-ba40-c70a6b7f1078', '1', 't', 'f', 'f', '-'], ['c4810eec-e59f-465c-8392-8b1a7af2698f', '1', 't', 'f', 'f', '-']]
  receipts, md5 of goals, md5 of ledger: [['3', 'd77c2b4f42530d590f317f68b431c2e2', 'a8ffad270e33b4858e80901298c84be8']]
nothing changed: False

RESULT: PASS
```

## row38.py

```python
"""S03-SEC-38, one-time probe: the relay as S02 was signed (commit 86fc247, its three packages) against a database at 0004.
Control: the same old relay against a database at 0003, where it must work. Synthetic data on a throwaway cluster only."""
import subprocess, sys, tarfile, tempfile
from io import BytesIO
from pathlib import Path

ROOT = Path("<repo>")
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
print("commit of the old relay:", git("rev-parse", COMMIT).decode().strip())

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

Local paths were replaced by <repo> after the run; nothing else was changed. To repeat it, put the repository path in `ROOT`.
