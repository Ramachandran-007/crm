#!/usr/bin/env bash
# Install a pinned, checksum-verified CI tool binary (ROS-001 / ROS-009; S01-SEC-73 "gitleaks pinned by
# exact version AND verified checksum"; A-11).
#
#   .github/scripts/install_tool.sh gitleaks|actionlint DEST_DIR
#
# Versions and SHA-256 values below were taken from the projects' own release checksum files on
# 2026-12-12 and re-verified against the downloaded linux tarballs. To upgrade: change the version AND
# every hash in one reviewed commit. A mismatch aborts before anything is extracted.
set -euo pipefail

tool="${1:?usage: install_tool.sh gitleaks|actionlint DEST_DIR}"
dest="${2:?usage: install_tool.sh gitleaks|actionlint DEST_DIR}"

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)        os=linux  arch_gl=x64   arch_al=amd64 ;;
  Linux-aarch64)       os=linux  arch_gl=arm64 arch_al=arm64 ;;
  Darwin-x86_64)       os=darwin arch_gl=x64   arch_al=amd64 ;;
  Darwin-arm64)        os=darwin arch_gl=arm64 arch_al=arm64 ;;
  *) echo "install_tool: unsupported platform $(uname -s)-$(uname -m)" >&2; exit 2 ;;
esac

case "$tool" in
  gitleaks)
    version=8.30.1
    asset="gitleaks_${version}_${os}_${arch_gl}.tar.gz"
    url="https://github.com/gitleaks/gitleaks/releases/download/v${version}/${asset}"
    case "$asset" in
      gitleaks_8.30.1_linux_x64.tar.gz)    sha=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb ;;
      gitleaks_8.30.1_linux_arm64.tar.gz)  sha=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080 ;;
      gitleaks_8.30.1_darwin_x64.tar.gz)   sha=dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709 ;;
      gitleaks_8.30.1_darwin_arm64.tar.gz) sha=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5 ;;
    esac ;;
  actionlint)
    version=1.7.12
    asset="actionlint_${version}_${os}_${arch_al}.tar.gz"
    url="https://github.com/rhysd/actionlint/releases/download/v${version}/${asset}"
    case "$asset" in
      actionlint_1.7.12_linux_amd64.tar.gz)  sha=8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 ;;
      actionlint_1.7.12_linux_arm64.tar.gz)  sha=325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6 ;;
      actionlint_1.7.12_darwin_amd64.tar.gz) sha=5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644 ;;
      actionlint_1.7.12_darwin_arm64.tar.gz) sha=aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f ;;
    esac ;;
  *) echo "install_tool: unknown tool '$tool'" >&2; exit 2 ;;
esac

if [[ -x "$dest/$tool" ]] && "$dest/$tool" --version 2>/dev/null | grep -q "$version"; then
  echo "install_tool: $tool $version already at $dest/$tool"; exit 0
fi
if [[ -x "$dest/$tool" ]] && "$dest/$tool" version 2>/dev/null | grep -q "$version"; then
  echo "install_tool: $tool $version already at $dest/$tool"; exit 0
fi

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
curl -sSfL --proto '=https' --tlsv1.2 -o "$tmp/$asset" "$url"
if command -v sha256sum >/dev/null; then got="$(sha256sum "$tmp/$asset" | cut -d' ' -f1)"; else got="$(shasum -a 256 "$tmp/$asset" | cut -d' ' -f1)"; fi
if [[ "$got" != "$sha" ]]; then
  echo "install_tool: SHA-256 MISMATCH for $asset: got $got, pinned $sha. Not installing." >&2
  exit 1
fi
mkdir -p "$dest" "$tmp/x"
tar -xzf "$tmp/$asset" -C "$tmp/x" "$tool"
install -m 0755 "$tmp/x/$tool" "$dest/$tool"
echo "install_tool: $tool $version ($asset, sha256 $sha) -> $dest/$tool"
