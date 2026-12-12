#!/usr/bin/env bash
# S01-SEC-73 (CI job `secret-scan`, A-04): gitleaks over the WHOLE repository, per the owner ruling
# "Secret scan scope" (docs/decisions/S01-ratified.md §8): no docs/** exclusion; allowlist only
# (a) the synthetic test key by path + fingerprint and (b) `example-*` placeholders (.gitleaks.toml).
# History only: (c) the ADR 1 baseline (.gitleaks-baseline.json, S01-ratified §8.4) of exactly the 12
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
#      SHA-256) and every finding whose fingerprint is NOT in it fails (gitleaks_baseline.py filter);
#   5. self-test (a): a runtime-generated AWS-key-shaped string, and a password URL, in a throwaway
#      directory must both be found (exit 1);
#      self-test (b): history baseline, in a throwaway git repository under $TMPDIR (never this repo):
#      commit 1 adds a runtime-generated password and is baselined; commit 2 changes the SAME
#      file/line/rule and adds a password URL. Both commit-2 findings must fail; commit 1 must not.
set -euo pipefail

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
if [[ -f "$key_path" ]]; then
  got="$(openssl pkey -in "$key_path" -pubout -outform DER 2>/dev/null | tail -c 32 | sha256sum | cut -d' ' -f1)"
  if [[ "$got" != "$key_fp" ]]; then
    echo "FINDING synthetic-key-fingerprint: $key_path has public-key fingerprint $got, pinned $key_fp." >&2
    echo "secret-scan: FAIL (allowlist (a) covers only the pinned synthetic key)" >&2
    exit 1
  fi
  echo "synthetic key at pinned path: fingerprint matches ($got)"
else
  echo "synthetic key: not present at $key_path; allowlist (a) is inert (no key file matches it)"
fi

# ---- 3. working tree (docs/** included) --------------------------------------------------------
echo "== secret-scan [working tree] ${#files[@]} tracked + untracked-not-ignored file(s), docs/** included"
mkdir -p "$tmp/tree"
(cd "$ROOT" && tr '\0' '\n' <"$tmp/files.z" | while IFS= read -r f; do
  [[ -f "$f" && ! -L "$f" ]] && cp --parents -- "$f" "$tmp/tree/"
done)
rc_tree=0
(cd "$tmp/tree" && "$GITLEAKS" dir --config "$CONFIG" --redact --no-banner --no-color --exit-code 1 -v .) || rc_tree=$?

# ---- 4. full history, ADR 1 baseline by fingerprint ---------------------------------------------
BASELINE_TOOL=(python3 -I "$ROOT/.github/scripts/gitleaks_baseline.py")
BASELINE_EXPECTED=12   # owner ruling ADR 1 (S01-ratified §8.4): exactly the 12 known history findings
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

rc_hist=0
if ((tree_only)); then
  echo "== secret-scan [history] skipped (--tree-only)"
else
  echo "== secret-scan [history] every commit of every ref; ADR 1 baseline $baseline_rel (by fingerprint)"
  "${BASELINE_TOOL[@]}" check "$BASELINE" --expect "$BASELINE_EXPECTED" --digest "$baseline_sha" || exit 2
  history_scan "$ROOT" "$tmp/history.json" || exit 2
  "${BASELINE_TOOL[@]}" filter "$tmp/history.json" "$BASELINE" || rc_hist=$?
  ((rc_hist <= 1)) || exit 2
fi

# ---- 5. self-test: the scanner can fail ----------------------------------------------------------
echo "== secret-scan [self-test] runtime-generated findings in a throwaway directory must be reported"
mkdir -p "$tmp/selftest"
akia="AKIA$(python3 -I -c 'import secrets; a="ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; print("".join(secrets.choice(a) for _ in range(16)))')"
pw="$(python3 -I -c 'import secrets; print(secrets.token_urlsafe(18))')"
printf 'aws_access_key_id = %s\n' "$akia" >"$tmp/selftest/leak.txt"
printf 'DSN = "postgresql://someone:%s@127.0.0.1:5432/db"\n' "$pw" >"$tmp/selftest/leak.py"
printf 'OK = "postgresql://someone:example-placeholder@127.0.0.1:5432/db"\n' >"$tmp/selftest/ok.py"
unset akia pw
set +e
(cd "$tmp/selftest" && "$GITLEAKS" dir --config "$CONFIG" --redact --no-banner --no-color --exit-code 1 -f json -r "$tmp/self.json" . >"$tmp/self.out" 2>&1)
rc_self=$?
set -e
self_ok="$(python3 -I - "$tmp/self.json" <<'PY'
import json, sys
f = json.load(open(sys.argv[1]))
rules = sorted({x["RuleID"] for x in f}); files = sorted({x["File"] for x in f})
ok = "aws-access-token" in rules and "revenueos-postgres-url-password" in rules and "ok.py" not in files
print(("ok" if ok else "FAIL") + f": rules={rules} files={files}")
PY
)"
if [[ $rc_self -ne 1 || "$self_ok" != ok* ]]; then
  cat "$tmp/self.out" >&2
  echo "secret-scan self-test: FAIL (exit $rc_self; $self_ok)" >&2
  exit 1
fi
echo "secret-scan self-test: $self_ok (exit 1, redacted; example-* placeholder not reported)"

echo "== secret-scan [self-test: history baseline] throwaway git repository; new findings must fail"
hs="$tmp/history-selftest"
mkdir -p "$hs"
tgit() { env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE git -C "$hs" -c user.name=secret-scan-selftest \
  -c user.email=selftest@invalid -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }
rnd() { python3 -I -c 'import secrets; print(secrets.token_hex(12))'; }
tgit init -q -b main
printf 'DB_PASSWORD=%s\n' "$(rnd)" >"$hs/app.env"
tgit add app.env && tgit commit -q -m "selftest 1"
history_scan "$hs" "$tmp/hs1.json" >/dev/null || exit 2
"${BASELINE_TOOL[@]}" build "$tmp/hs1.json" -o "$tmp/hs-baseline.json" >/dev/null || exit 2
printf 'DB_PASSWORD=%s\n' "$(rnd)" >"$hs/app.env"                                       # same file/line/rule
printf 'DSN = "postgresql://someone:%s@127.0.0.1:5432/db"\n' "$(rnd)" >"$hs/leak.py"    # new file
tgit add app.env leak.py && tgit commit -q -m "selftest 2"
history_scan "$hs" "$tmp/hs2.json" >/dev/null || exit 2
set +e
"${BASELINE_TOOL[@]}" check "$tmp/hs-baseline.json" --expect 1 >/dev/null; c_ok=$?
"${BASELINE_TOOL[@]}" check "$tmp/hs-baseline.json" --expect 2 >/dev/null 2>&1; c_count=$?
"${BASELINE_TOOL[@]}" filter "$tmp/hs1.json" "$tmp/hs-baseline.json" >"$tmp/hs-f1.out"; f1=$?
"${BASELINE_TOOL[@]}" filter "$tmp/hs2.json" "$tmp/hs-baseline.json" >"$tmp/hs-f2.out"; f2=$?
set -e
hs_ok="$(python3 -I -c '
import json, sys
rep = json.load(open(sys.argv[1])); base = {e["Fingerprint"] for e in json.load(open(sys.argv[2]))}
out = open(sys.argv[3]).read()
new = [f for f in rep if f["Fingerprint"] not in base]
same = [f for f in new if f["File"] == "app.env"]
ok = (len(rep) == 3 and len(base) == 1 and len(new) == 2 and len(same) == 1
      and {f["RuleID"] for f in new} == {"revenueos-password-assignment", "revenueos-postgres-url-password"}
      and out.count("NEW FINDING") == 2)
print(("ok" if ok else "FAIL") + f": 3 findings in 2 commits, 1 baselined, {len(new)} new "
      f"(incl. {len(same)} on the baselined file/line/rule in a new commit)")
' "$tmp/hs2.json" "$tmp/hs-baseline.json" "$tmp/hs-f2.out")"
if [[ $c_ok -ne 0 || $c_count -ne 2 || $f1 -ne 0 || $f2 -ne 1 || "$hs_ok" != ok* ]]; then
  cat "$tmp/hs-f1.out" "$tmp/hs-f2.out" >&2
  echo "secret-scan history-baseline self-test: FAIL (check $c_ok/$c_count; filter baselined-only exit $f1 want 0, with new exit $f2 want 1; $hs_ok)" >&2
  exit 1
fi
echo "secret-scan history-baseline self-test: $hs_ok; filter exit 0 on baselined-only, exit 1 with new findings; wrong pinned count exit 2"

if ((rc_tree || rc_hist)); then
  echo "secret-scan: FAIL (working tree exit $rc_tree, history exit $rc_hist)" >&2
  exit 1
fi
if ((tree_only)); then echo "secret-scan: PASS (working tree clean; history not scanned)"
else echo "secret-scan: PASS (working tree clean; history: no finding outside the $BASELINE_EXPECTED baselined fingerprints)"; fi
