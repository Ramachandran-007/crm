#!/usr/bin/env bash
# S01-SEC-73 (CI job `secret-scan`, A-04): gitleaks over the WHOLE repository, per the owner ruling
# "Secret scan scope" (docs/decisions/S01-ratified.md §8): no docs/** exclusion; allowlist only
# (a) the synthetic test key by path + fingerprint and (b) `example-*` placeholders (.gitleaks.toml).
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
#   4. HISTORY: `gitleaks git --log-opts=--all` over every commit of every ref (skipped by --tree-only);
#   5. self-test: a runtime-generated AWS-key-shaped string, and a password URL, in a throwaway
#      directory must both be found (exit 1).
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

# ---- 4. full history ---------------------------------------------------------------------------
rc_hist=0
if ((tree_only)); then
  echo "== secret-scan [history] skipped (--tree-only)"
else
  echo "== secret-scan [history] every commit of every ref"
  "$GITLEAKS" git --config "$CONFIG" --redact --no-banner --no-color --exit-code 1 -v --log-opts="--all" "$ROOT" || rc_hist=$?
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

if ((rc_tree || rc_hist)); then
  echo "secret-scan: FAIL (working tree exit $rc_tree, history exit $rc_hist)" >&2
  exit 1
fi
if ((tree_only)); then echo "secret-scan: PASS (working tree clean; history not scanned)"; else echo "secret-scan: PASS (working tree and history clean)"; fi
