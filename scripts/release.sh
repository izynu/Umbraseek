#!/usr/bin/env bash
# Build a release artifact and its checksum.
#
# The artifact is a source tarball plus a SHA-256 file. Signing is left to the
# maintainer; this script never invents a signature it cannot produce.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/ui.sh
source "$SCRIPT_DIR/lib/ui.sh"

OUT_DIR="${1:-$ROOT/dist}"
VERSION="$(sed -nE 's/^__version__ = "([^"]+)"/\1/p' "$ROOT/src/umbraseek/__init__.py")"
NAME="umbraseek-$VERSION"

umb_banner "release builder"
umb_step_total 5

umb_step "Checking version"
[ -n "$VERSION" ] || { umb_fail "could not read __version__"; exit 1; }
umb_ok "version $VERSION"

umb_step "Running the test suite before release"
PY="${UMBRASEEK_TEST_PYTHON:-$ROOT/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
if PYTHONPATH="$ROOT/src" "$PY" -m pytest "$ROOT/tests" -q >/tmp/umb-release-tests.log 2>&1; then
  umb_ok "tests passed"
else
  umb_fail "tests failed; refusing to build a release"
  tail -n 15 /tmp/umb-release-tests.log | while IFS= read -r line; do umb_detail "$line"; done
  exit 1
fi

umb_step "Building source archive"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/$NAME.tar.gz" "$OUT_DIR/$NAME.tar.gz.sha256"
tar -czf "$OUT_DIR/$NAME.tar.gz" \
  -C "$ROOT" \
  --exclude='.venv' --exclude='__pycache__' --exclude='.pytest_cache' \
  --exclude='dist' --exclude='.git' --exclude='node_modules' \
  src tests docs scripts website config install.sh update.sh uninstall.sh \
  pyproject.toml README.md LICENSE requirements.lock .github 2>/dev/null || \
  tar -czf "$OUT_DIR/$NAME.tar.gz" -C "$ROOT" \
    --exclude='.venv' --exclude='__pycache__' --exclude='dist' --exclude='.git' \
    src docs scripts install.sh update.sh uninstall.sh pyproject.toml README.md LICENSE
umb_ok "$OUT_DIR/$NAME.tar.gz"

umb_step "Computing checksum"
( cd "$OUT_DIR" && sha256sum "$NAME.tar.gz" >"$NAME.tar.gz.sha256" )
umb_ok "$(cat "$OUT_DIR/$NAME.tar.gz.sha256")"

umb_step "Verifying archive"
tar -tzf "$OUT_DIR/$NAME.tar.gz" >/dev/null && umb_ok "archive reads back cleanly"

umb_summary "Release summary"
printf '\nArtifacts in %s\n' "$OUT_DIR"
printf 'Signing is the maintainer'"'"'s responsibility: gpg --detach-sign --armor %s\n' "$NAME.tar.gz"
