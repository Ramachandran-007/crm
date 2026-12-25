#!/usr/bin/env bash
# S01-SEC-73 (CI job `secret-scan`, A-04): gitleaks over the WHOLE repository, per the owner ruling
# "Secret scan scope" (docs/decisions/S01-ratified.md §8): no docs/** exclusion; allowlist only
# (a) the synthetic test key by path + fingerprint and (b) `example-*` placeholders (.gitleaks.toml).
# History only: (c) the Q-83 (ADR 1) baseline (.gitleaks-baseline.json, S01-ratified §8.4) of exactly the 12
# known history findings, keyed by gitleaks fingerprint; count and fingerprint-set SHA-256 are pinned.
#
#   GITLEAKS=/path/to/gitleaks .github/scripts/secret_scan.sh [--tree-only]
#
# Steps (all must pass; exit 1 on any finding, 2 on a setup problem):
#   1. pinned gitleaks version;
#   2. synthetic-key check: every file holding a PRIVATE KEY block is listed; the one at the
#      allowlisted path must have the fingerprint pinned in .gitleaks.toml (a different key at that
#      path fails; any key elsewhere is left for gitleaks to report);
#   3. WORKING TREE: every tracked and untracked-not-ignored file (docs/** included) is copied to a
#      temporary directory and scanned with `gitleaks dir`, so uncommitted files are covered too;
#   4. HISTORY: `gitleaks git --log-opts=--all` over every commit of every ref (skipped by --tree-only),
#      redacted JSON report; the baseline is validated (exactly 12 entries, pinned fingerprint-set
#      SHA-256) and every finding whose fingerprint is NOT in it fails (gitleaks_baseline.py filter).
#      SR-23, full history or FAIL: before the scan, `preflight` refuses a shallow or partial clone,
#      grafts/replace refs, and any baseline commit that is missing or unreachable from every ref;
#      after it, `filter` refuses a gitleaks commit count outside 1..(reachable commits) and ANY
#      baseline entry not seen in the scan (no history-rewrite policy exists, so unseen = fail);
#   5. self-tests, all on runtime-generated values in throwaway locations under $TMPDIR (never this repo):
#      (a) S01-SEC-73 (4)(i)-(iv), `gitleaks dir` over a throwaway directory: (i) an AWS-key-shaped
#          string and (ii) a password URL are reported, (iii) an `example-*` password URL is not,
#          (iv) `-not-a-secret` values (the retired convention, as an assignment and in a URL) ARE
#          reported;
#      (v) S01-SEC-73 (4)(v): the step-2 fingerprint check, run on a throwaway directory, passes with
#          the pinned key at the pinned path (control) and FAILS with a different, freshly generated
#          Ed25519 key, and with a non-key file, at that path;
#      (b) history baseline, in a throwaway git repository: commit 1 adds a password and is
#          baselined (history check exit 0); commit 2 changes the SAME file/line/rule and adds a
#          password URL: both commit-2 findings must fail (exit 1), commit 1 must not;
#      (c) SR-23: the same history check on a shallow clone of that repository fails (exit 2);
#      (d) SR-23: a baseline entry whose commit is not in the repository fails (exit 2);
#      (e) SR-23: a baseline entry whose commit exists but is no longer reachable (branch deleted)
#          fails (exit 2), after the same baseline passed while the branch existed;
#      (f) SR-23: a baseline entry on a reachable commit that the scan does not see fails (exit 2).
set -euo pipefail
# SR-23: no inherited GIT_* variable (GIT_DIR, GIT_OBJECT_DIRECTORY, GIT_REPLACE_REF_BASE, ...) may
# point git, and so gitleaks, at another repository or object store.
while IFS= read -r v; do unset "$v"; done < <(compgen -e | grep '^GIT_' || true)

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
GITLEAKS="${GITLEAKS:-gitleaks}"
CONFIG="$ROOT/.gitleaks.toml"
PINNED=8.30.1
tree_only=0
[[ "${1:-}" == --tree-only ]] && tree_only=1

command -v "$GITLEAKS" >/dev/null || { echo "secret-scan: gitleaks not found; run 'make tools' (pinned $PINNED)" >&2; exit 2; }
GITLEAKS="$(realpath "$(command -v "$GITLEAKS")")"
ver="$("$GITLEAKS" version 2>/dev/null || true)"
[[ "$ver" == "$PINNED" || "$ver" == "v$PINNED" ]] || { echo "secret-scan: gitleaks '$ver' != pinned $PINNED; run 'make tools'" >&2; exit 2; }
command -v openssl >/dev/null || { echo "secret-scan: openssl is required for the synthetic-key fingerprint check" >&2; exit 2; }
echo "secret-scan: gitleaks $ver ($GITLEAKS), config .gitleaks.toml"

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
cd "$ROOT"

# ---- 2. synthetic key: path + fingerprint ------------------------------------------------------
key_path="$(sed -n 's/^# synthetic-key-path: //p' "$CONFIG")"
key_fp="$(sed -n 's/^# synthetic-key-fingerprint-sha256: //p' "$CONFIG")"
[[ -n "$key_path" && "$key_fp" =~ ^[0-9a-f]{64}$ ]] || { echo "secret-scan: .gitleaks.toml lacks the pinned synthetic-key path/fingerprint" >&2; exit 2; }
esc_path="$(printf '%s' "$key_path" | sed 's/\./\\./g')"
grep -qF "'''^${esc_path}\$'''" "$CONFIG" \
  || { echo "secret-scan: allowlist (a) path regex does not match the pinned synthetic-key path" >&2; exit 2; }
echo "== secret-scan [synthetic key] pinned path $key_path, fingerprint $key_fp"
git ls-files -z --cached --others --exclude-standard >"$tmp/files.z"
mapfile -d '' files <"$tmp/files.z"
key_files=()
for f in "${files[@]}"; do
  [[ -f "$f" ]] && grep -Iq -- '-----BEGIN [A-Z ]*PRIVATE KEY-----' "$f" 2>/dev/null && key_files+=("$f")
done
echo "files with a PRIVATE KEY block: ${#key_files[@]} ${key_files[*]:-}"
# $1 = directory holding the pinned path. Exit 0 fingerprint matches, 1 any other key or content, 3 no
# file at the path. Sets key_got. A file openssl cannot read hashes as the empty input: fails closed.
synthetic_key_check() {
  local f="$1/$key_path"
  key_got=""
  [[ -f "$f" ]] || return 3
  key_got="$( { openssl pkey -in "$f" -pubout -outform DER 2>/dev/null || true; } | tail -c 32 | sha256sum | cut -d' ' -f1)"
  [[ "$key_got" == "$key_fp" ]]
}
rc_key=0
synthetic_key_check "$ROOT" || rc_key=$?
case $rc_key in
  0) echo "synthetic key at pinned path: fingerprint matches ($key_got)" ;;
  3) echo "synthetic key: not present at $key_path; allowlist (a) is inert (no key file matches it)" ;;
  *) echo "FINDING synthetic-key-fingerprint: $key_path has public-key fingerprint $key_got, pinned $key_fp." >&2
     echo "secret-scan: FAIL (allowlist (a) covers only the pinned synthetic key)" >&2
     exit 1 ;;
esac

# ---- 3. working tree (docs/** included) --------------------------------------------------------
echo "== secret-scan [working tree] ${#files[@]} tracked + untracked-not-ignored file(s), docs/** included"
mkdir -p "$tmp/tree"
(cd "$ROOT" && tr '\0' '\n' <"$tmp/files.z" | while IFS= read -r f; do
  [[ -f "$f" && ! -L "$f" ]] && cp --parents -- "$f" "$tmp/tree/"
done)
rc_tree=0
(cd "$tmp/tree" && "$GITLEAKS" dir --config "$CONFIG" --redact --no-banner --no-color --exit-code 1 -v .) || rc_tree=$?

# ---- 4. full history, Q-83 (ADR 1) baseline by fingerprint ---------------------------------------------
BASELINE_TOOL=(python3 -I "$ROOT/.github/scripts/gitleaks_baseline.py")
BASELINE_EXPECTED=12   # owner ruling Q-83 (ADR 1) (S01-ratified §8.4): exactly the 12 known history findings
baseline_rel="$(sed -n 's/^# history-baseline-path: //p' "$CONFIG")"
baseline_sha="$(sed -n 's/^# history-baseline-sha256: //p' "$CONFIG")"
[[ "$baseline_rel" == .gitleaks-baseline.json && "$baseline_sha" =~ ^[0-9a-f]{64}$ ]] \
  || { echo "secret-scan: .gitleaks.toml lacks the pinned history-baseline path/sha256" >&2; exit 2; }
BASELINE="$ROOT/$baseline_rel"
[[ -f "$BASELINE" ]] || { echo "secret-scan: history baseline $baseline_rel missing" >&2; exit 2; }

# gitleaks git, redacted JSON report; exit 0 = no finding, 1 = finding(s), anything else = scanner error.
history_scan() { # $1 repo, $2 report path
  local rc=0
  "$GITLEAKS" git --config "$CONFIG" --redact --no-banner --no-color --exit-code 1 \
    -f json -r "$2" --log-opts="--all" "$1" >"$2.log" 2>&1 || rc=$?
  if ((rc != 0 && rc != 1)); then cat "$2.log" >&2; echo "secret-scan: gitleaks git exited $rc (scanner error)" >&2; return 2; fi
  grep -oE '[0-9]+ commits scanned|leaks found: [0-9]+|no leaks found' "$2.log" | sed 's/^/gitleaks: /' || true
}

# The whole history check, used for this repository AND every history self-test, so the self-tests
# exercise exactly the production path. $1 repo, $2 baseline, $3 pinned entry count, $4 pinned
# fingerprint-set sha256 ('' = not pinned), $5 report path.
# Exit 0 = every finding baselined and the scan was complete; 1 = new finding(s); 2 = lint/pin
# failure, incomplete history (SR-23) or scanner error. Every failure prints its reason.
history_check() {
  local rc=0 n
  "${BASELINE_TOOL[@]}" check "$2" --expect "$3" ${4:+--digest "$4"} || return 2
  "${BASELINE_TOOL[@]}" preflight "$1" "$2" || return 2
  history_scan "$1" "$5" || return 2
  n="$(grep -oE '[0-9]+ commits scanned' "$5.log" | head -n 1 | grep -oE '^[0-9]+' || true)"
  [[ -n "$n" ]] || { echo "secret-scan: gitleaks reported no commit count; cannot prove a full-history scan" >&2; return 2; }
  "${BASELINE_TOOL[@]}" filter "$5" "$2" --repo "$1" --commits-scanned "$n" || rc=$?
  return "$rc"
}

rc_hist=0
if ((tree_only)); then
  echo "== secret-scan [history] skipped (--tree-only)"
else
  echo "== secret-scan [history] every commit of every ref; Q-83 (ADR 1) baseline $baseline_rel (by fingerprint); full history required (SR-23)"
  history_check "$ROOT" "$BASELINE" "$BASELINE_EXPECTED" "$baseline_sha" "$tmp/history.json" || rc_hist=$?
  if ((rc_hist > 1)); then
    echo "secret-scan: FAIL: the history check could not establish a complete, baselined history scan (exit $rc_hist; reasons above)" >&2
    exit 2
  fi
fi

# ---- 5. self-test: the scanner can fail ----------------------------------------------------------
echo "== secret-scan [self-test (a)] S01-SEC-73 (4)(i)-(iv): runtime-generated findings in a throwaway directory"
mkdir -p "$tmp/selftest"
akia="AKIA$(python3 -I -c 'import secrets; a="ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; print("".join(secrets.choice(a) for _ in range(16)))')"
pw="$(python3 -I -c 'import secrets; print(secrets.token_urlsafe(18))')"
# (iv) the retired `-not-a-secret` convention: built at runtime so this script holds no such literal.
nas="local-$(python3 -I -c 'import secrets; print(secrets.token_hex(6))')-not-a-""secret"
printf 'aws_access_key_id = %s\n' "$akia" >"$tmp/selftest/leak.txt"                          # (i)
printf 'DSN = "postgresql://someone:%s@127.0.0.1:5432/db"\n' "$pw" >"$tmp/selftest/leak.py"   # (ii)
printf 'OK = "postgresql://someone:example-placeholder@127.0.0.1:5432/db"\n' >"$tmp/selftest/ok.py"  # (iii)
{ printf 'REVENUEOS_APP_PASSWORD=%s\n' "$nas"                                                  # (iv)
  printf 'REVENUEOS_APP_DATABASE_URL=postgresql://revenueos_app:%s@127.0.0.1:55432/revenueos\n' "$nas"
} >"$tmp/selftest/old-convention.env"
unset akia pw nas
set +e
(cd "$tmp/selftest" && "$GITLEAKS" dir --config "$CONFIG" --redact --no-banner --no-color --exit-code 1 -f json -r "$tmp/self.json" . >"$tmp/self.out" 2>&1)
rc_self=$?
set -e
self_ok="$(python3 -I - "$tmp/self.json" <<'PY'
import json, sys
f = json.load(open(sys.argv[1]))
by_file = {}
for x in f:
    by_file.setdefault(x["File"], set()).add(x["RuleID"])
url, assign = "revenueos-postgres-url-password", "revenueos-password-assignment"
checks = {
    "(i) aws key reported": "aws-access-token" in by_file.get("leak.txt", set()),
    "(ii) password URL reported": url in by_file.get("leak.py", set()),
    "(iii) example-* URL not reported": "ok.py" not in by_file,
    "(iv) -not-a-secret assignment and URL reported": by_file.get("old-convention.env", set()) >= {url, assign},
}
bad = [k for k, v in checks.items() if not v]
summary = {k: sorted(v) for k, v in sorted(by_file.items())}
print(("ok" if not bad else "FAIL " + "; ".join(bad)) + f": findings by file {summary}")
PY
)"
if [[ $rc_self -ne 1 || "$self_ok" != ok* ]]; then
  cat "$tmp/self.out" >&2
  echo "secret-scan self-test (a): FAIL (exit $rc_self; $self_ok)" >&2
  exit 1
fi
echo "secret-scan self-test (a): $self_ok (exit 1, redacted; (i),(ii),(iv) reported, (iii) example-* not reported)"

echo "== secret-scan [self-test (v)] S01-SEC-73 (4)(v): another key at the synthetic-key path fails the fingerprint check"
kt="$tmp/keytest"
mkdir -p "$kt/$(dirname "$key_path")"
v_ctl=skipped
if [[ -f "$key_path" ]]; then           # control: the pinned key at the pinned path passes
  cp -- "$key_path" "$kt/$key_path"
  v_ctl=0; synthetic_key_check "$kt" || v_ctl=$?
fi
openssl genpkey -algorithm ed25519 -out "$kt/$key_path" 2>/dev/null \
  || { echo "secret-scan self-test (v): openssl cannot generate an Ed25519 key" >&2; exit 2; }
v_other=0; synthetic_key_check "$kt" || v_other=$?
other_fp="$key_got"
printf 'not a key\n' >"$kt/$key_path"
v_junk=0; synthetic_key_check "$kt" || v_junk=$?
rm -rf -- "$kt"
if [[ "$v_ctl" != 0 && "$v_ctl" != skipped ]] || ((v_other != 1 || v_junk != 1)); then
  echo "secret-scan self-test (v): FAIL (pinned key: exit $v_ctl want 0; other Ed25519 key: exit $v_other want 1; non-key: exit $v_junk want 1)" >&2
  exit 1
fi
echo "secret-scan self-test (v): ok: pinned key exit $v_ctl; a fresh Ed25519 key (fingerprint ${other_fp:0:12}...) exit 1; a non-key file exit 1"

echo "== secret-scan [self-test (b)-(f)] history baseline + SR-23 full-history checks, throwaway git repository"
hs="$tmp/history-selftest"
mkdir -p "$hs"
tgit() { git -C "$1" -c user.name=secret-scan-selftest -c user.email=selftest@invalid -c commit.gpgsign=false \
  -c core.hooksPath=/dev/null "${@:2}"; }
rnd() { python3 -I -c 'import secrets; print(secrets.token_hex(12))'; }
# Runs history_check with all output captured; sets st_rc and st_out (the captured file).
st_run() { # $1 label, $2 repo, $3 baseline, $4 expected entries
  st_out="$tmp/st-$1.out"; st_rc=0
  history_check "$2" "$3" "$4" "" "$tmp/st-$1.json" >"$st_out" 2>&1 || st_rc=$?
}
st_fail() { cat "$st_out" >&2; echo "secret-scan history self-test $1: FAIL ($2)" >&2; exit 1; }
# Appends one entry (commit, file) to a copy of a baseline. $1 in, $2 out, $3 commit, $4 file.
add_entry() {
  python3 -I - "$@" <<'PY'
import json, sys
src, dst, commit, path = sys.argv[1:5]
rule, line = "revenueos-password-assignment", 1
e = json.load(open(src))
e.append({"Fingerprint": f"{commit}:{path}:{rule}:{line}", "Commit": commit, "File": path, "RuleID": rule, "StartLine": line})
json.dump(e, open(dst, "w"), indent=2)
PY
}
tgit "$hs" init -q -b main
printf 'throwaway self-test repository\n' >"$hs/README"
tgit "$hs" add README && tgit "$hs" commit -q -m "selftest 0 (root, no finding)"
printf 'DB_PASSWORD=%s\n' "$(rnd)" >"$hs/app.env"
tgit "$hs" add app.env && tgit "$hs" commit -q -m "selftest 1"
history_scan "$hs" "$tmp/hs1.json" >/dev/null || exit 2
"${BASELINE_TOOL[@]}" build "$tmp/hs1.json" -o "$tmp/hs-baseline.json" >/dev/null || exit 2
c1="$(tgit "$hs" rev-parse HEAD)"

# (b) baselined only -> 0; then a new commit on the same file/line/rule plus a new file -> 1.
st_run b0 "$hs" "$tmp/hs-baseline.json" 1
((st_rc == 0)) || st_fail "(b) baselined-only" "exit $st_rc, want 0"
c_count=0; "${BASELINE_TOOL[@]}" check "$tmp/hs-baseline.json" --expect 2 >/dev/null 2>&1 || c_count=$?
((c_count == 2)) || st_fail "(b) wrong pinned count" "check exit $c_count, want 2"
printf 'DB_PASSWORD=%s\n' "$(rnd)" >"$hs/app.env"                                       # same file/line/rule
printf 'DSN = "postgresql://someone:%s@127.0.0.1:5432/db"\n' "$(rnd)" >"$hs/leak.py"    # new file
tgit "$hs" add app.env leak.py && tgit "$hs" commit -q -m "selftest 2"
c2="$(tgit "$hs" rev-parse HEAD)"
st_run b1 "$hs" "$tmp/hs-baseline.json" 1
hs_ok="$(python3 -I -c '
import json, sys
rep = json.load(open(sys.argv[1])); base = {e["Fingerprint"] for e in json.load(open(sys.argv[2]))}
out = open(sys.argv[3]).read()
new = [f for f in rep if f["Fingerprint"] not in base]
same = [f for f in new if f["File"] == "app.env"]
ok = (len(rep) == 3 and len(base) == 1 and len(new) == 2 and len(same) == 1
      and {f["RuleID"] for f in new} == {"revenueos-password-assignment", "revenueos-postgres-url-password"}
      and out.count("NEW FINDING") == 2 and "FAIL (incomplete scan)" not in out)
print(("ok" if ok else "FAIL") + f": 3 findings in commits 1-2, 1 baselined, {len(new)} new "
      f"(incl. {len(same)} on the baselined file/line/rule in a new commit)")
' "$tmp/st-b1.json" "$tmp/hs-baseline.json" "$st_out")"
[[ $st_rc -eq 1 && "$hs_ok" == ok* ]] || st_fail "(b) new findings" "exit $st_rc want 1; $hs_ok"
echo "secret-scan history self-test (b): $hs_ok; baselined-only exit 0, with new findings exit 1, wrong pinned count exit 2"

# Baseline of everything now in history (3 entries) for (c)-(f); it must pass on the full repository.
"${BASELINE_TOOL[@]}" build "$tmp/st-b1.json" -o "$tmp/hs-all.json" >/dev/null || exit 2
st_run c0 "$hs" "$tmp/hs-all.json" 3
((st_rc == 0)) || st_fail "(c) control: full clone, full baseline" "exit $st_rc, want 0"

# (c) shallow clone holding every baseline commit (depth 2 = commits 1 and 2, not the root): must fail.
git clone -q --no-local --depth 2 "file://$hs" "$tmp/hs-shallow" 2>/dev/null
[[ "$(git -C "$tmp/hs-shallow" rev-parse --is-shallow-repository)" == true ]] || st_fail "(c) shallow" "clone is not shallow"
st_run c "$tmp/hs-shallow" "$tmp/hs-all.json" 3
[[ $st_rc -eq 2 ]] && grep -q 'shallow clone' "$st_out" && ! grep -q 'not in this repository' "$st_out" \
  || st_fail "(c) shallow clone" "exit $st_rc, want 2 with reason 'shallow clone'"
echo "secret-scan history self-test (c): ok: shallow clone (every baseline commit present) exit 2: $(grep -m1 -o 'shallow clone[^;]*' "$st_out")"

# (d) a baseline entry whose commit is not in the repository: must fail.
missing="$(python3 -I -c 'import secrets; print(secrets.token_hex(20))')"
add_entry "$tmp/hs-all.json" "$tmp/hs-missing.json" "$missing" app.env
st_run d "$hs" "$tmp/hs-missing.json" 4
[[ $st_rc -eq 2 ]] && grep -q "baseline commit ${missing:0:12} is not in this repository" "$st_out" \
  || st_fail "(d) missing commit" "exit $st_rc, want 2 with reason 'not in this repository'"
echo "secret-scan history self-test (d): ok: baseline commit ${missing:0:12} absent from the repository exit 2"

# (e) a commit that exists but is unreachable: baseline passes while its branch exists, fails after deletion.
tgit "$hs" checkout -q -b side
printf 'SIDE_PASSWORD=%s\n' "$(rnd)" >"$hs/side.env"
tgit "$hs" add side.env && tgit "$hs" commit -q -m "selftest side branch"
cs="$(tgit "$hs" rev-parse HEAD)"
tgit "$hs" checkout -q main
history_scan "$hs" "$tmp/hs-side.json" >/dev/null || exit 2
"${BASELINE_TOOL[@]}" build "$tmp/hs-side.json" -o "$tmp/hs-side-base.json" >/dev/null || exit 2
st_run e0 "$hs" "$tmp/hs-side-base.json" 4
((st_rc == 0)) || st_fail "(e) control: side branch present" "exit $st_rc, want 0"
tgit "$hs" branch -q -D side
tgit "$hs" cat-file -e "$cs^{commit}" || st_fail "(e) unreachable" "the side commit object is gone (want present but unreachable)"
st_run e "$hs" "$tmp/hs-side-base.json" 4
[[ $st_rc -eq 2 ]] && grep -q "baseline commit ${cs:0:12} exists but is not reachable" "$st_out" \
  || st_fail "(e) unreachable commit" "exit $st_rc, want 2 with reason 'not reachable'"
echo "secret-scan history self-test (e): ok: same baseline exit 0 with the branch, exit 2 once commit ${cs:0:12} is unreachable"

# (f) an entry on a reachable commit that the scan never reports (README has no finding): must fail.
add_entry "$tmp/hs-all.json" "$tmp/hs-unseen.json" "$c1" README
st_run f "$hs" "$tmp/hs-unseen.json" 4
[[ $st_rc -eq 2 ]] && grep -q 'baseline entry not seen: README' "$st_out" && ! grep -q 'preflight: FAIL' "$st_out" \
  || st_fail "(f) unseen entry" "exit $st_rc, want 2 with reason 'baseline entry not seen'"
echo "secret-scan history self-test (f): ok: reachable commit ${c1:0:12}, entry never seen in the scan, exit 2"
unset c1 c2 cs missing

if ((rc_tree || rc_hist)); then
  echo "secret-scan: FAIL (working tree exit $rc_tree, history exit $rc_hist)" >&2
  exit 1
fi
if ((tree_only)); then echo "secret-scan: PASS (working tree clean; history not scanned)"
else echo "secret-scan: PASS (working tree clean; history: no finding outside the $BASELINE_EXPECTED baselined fingerprints)"; fi
