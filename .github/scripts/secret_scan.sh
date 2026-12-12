#!/usr/bin/env bash
# S01-SEC-73 (CI job `secret-scan`, A-04): gitleaks over the FULL git history, plus a negative
# self-test that proves the scanner can fail. Used by `make scan` and .github/workflows/ci.yml.
#
#   GITLEAKS=/path/to/gitleaks .github/scripts/secret_scan.sh
#
# Note: `gitleaks git` scans commits only. Uncommitted files are covered once they are committed
# (every PR commit is scanned in CI).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
GITLEAKS="${GITLEAKS:-gitleaks}"
PINNED=8.30.1

command -v "$GITLEAKS" >/dev/null || { echo "secret-scan: gitleaks not found; run 'make tools' (pinned $PINNED)" >&2; exit 2; }
ver="$("$GITLEAKS" version 2>/dev/null || true)"
[[ "$ver" == "$PINNED" || "$ver" == "v$PINNED" ]] || { echo "secret-scan: gitleaks '$ver' != pinned $PINNED; run 'make tools'" >&2; exit 2; }

echo "== secret-scan: repository history (all refs), config .gitleaks.toml"
"$GITLEAKS" git --config "$ROOT/.gitleaks.toml" --redact --no-banner --exit-code 1 --log-opts="--all" "$ROOT"

echo "== secret-scan self-test: a runtime-generated AWS-key-shaped string in a throwaway repo must be found"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
git -C "$tmp" init -q
key="AKIA$(python3 -I -c 'import secrets; a="ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; print("".join(secrets.choice(a) for _ in range(16)))')"
printf 'aws_access_key_id = %s\n' "$key" > "$tmp/leak.txt"
unset key
git -C "$tmp" add leak.txt
git -C "$tmp" -c user.email=ci@example.invalid -c user.name=ci -c commit.gpgsign=false commit -qm self-test
set +e
"$GITLEAKS" git --config "$ROOT/.gitleaks.toml" --redact --no-banner --exit-code 1 --log-opts="--all" "$tmp" >"$tmp/out.txt" 2>&1
rc=$?
set -e
if [[ $rc -ne 1 ]] || ! grep -q "leaks found: 1" "$tmp/out.txt"; then
  cat "$tmp/out.txt" >&2
  echo "secret-scan self-test: FAIL (exit $rc; expected exit 1 with exactly one finding)" >&2
  exit 1
fi
echo "secret-scan self-test: ok (exit 1, 1 finding, redacted)"
