#!/usr/bin/env bash
# Umbraseek updater.
#
# Updates an existing installation from the source tree it was installed from,
# or from the official repository when a release archive is available. The
# update is staged, validated and health-checked, and is rolled back if the
# new version fails its own self check.
#
# Usage:
#   ./update.sh --check      report whether an update is available
#   ./update.sh              stage, validate, activate, health check
#   ./update.sh --rollback   restore the most recent kept backup
#   ./update.sh --prefix DIR use a non-default installation
#   ./update.sh --yes        do not prompt

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/ui.sh
source "$SCRIPT_DIR/scripts/lib/ui.sh"

PREFIX="${UMBRASEEK_HOME:-$HOME/.umbraseek}"
CHECK_ONLY=0
ROLLBACK=0
ASSUME_YES=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --rollback) ROLLBACK=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    --prefix=*) PREFIX="${1#*=}" ;;
    --prefix)
      shift
      [ "$#" -gt 0 ] || { printf '%s\n' "--prefix requires a directory" >&2; exit 2; }
      PREFIX="$1" ;;
    --plain) UMBRASEEK_PLAIN=1 ;;
    -h|--help)
      sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      printf 'unknown option: %s\n' "$1" >&2
      exit 2 ;;
  esac
  shift
done

PREFIX="${PREFIX/#\~/$HOME}"
MANIFEST="$PREFIX/install-manifest.json"
APP_ROOT="$PREFIX/app"
VENV="$PREFIX/venv"
VENV_PY="$VENV/bin/python"
BACKUP_ROOT="$PREFIX/backups"
SOURCE_VERSION_FILE="$SCRIPT_DIR/src/umbraseek/__init__.py"

umb_banner "updater"
trap 'umb_cleanup_hook' INT TERM

umb_step_total 9

# ---------------------------------------------------------------------------
# Rollback path is handled entirely separately.
# ---------------------------------------------------------------------------

if [ "$ROLLBACK" = "1" ]; then
  umb_step "Locating the most recent backup"
  LATEST="$(ls -1dt "$BACKUP_ROOT"/app-* 2>/dev/null | head -n1 || true)"
  if [ -z "$LATEST" ]; then
    umb_fail "no application backup found under $BACKUP_ROOT"
    exit 1
  fi
  umb_ok "found $LATEST"
  umb_step "Restoring"
  if [ -d "$APP_ROOT" ]; then
    FAILED="$BACKUP_ROOT/failed-$(date +%Y%m%d-%H%M%S)"
    mv "$APP_ROOT" "$FAILED"
    umb_info "current application moved to $FAILED"
  fi
  cp -a "$LATEST" "$APP_ROOT"
  umb_ok "restored from backup"

  umb_step "Reinstalling the restored version"
  if "$VENV_PY" -m pip install --quiet --disable-pip-version-check --force-reinstall --no-deps "$APP_ROOT" 2>/tmp/umb-rollback-pip.log; then
    umb_ok "package reinstalled"
  else
    umb_fail "could not reinstall the restored package"
    exit 1
  fi

  umb_step "Health check"
  if "$PREFIX/bin/umbraseek" version >/dev/null 2>&1; then
    umb_ok "restored version runs: $("$PREFIX/bin/umbraseek" version | head -n1)"
  else
    umb_fail "the restored version does not run"
    exit 1
  fi
  umb_summary "Rollback summary"
  exit 0
fi

# ---------------------------------------------------------------------------
# 1. Identify the installation
# ---------------------------------------------------------------------------

umb_step "Identifying the installation"

if [ ! -f "$MANIFEST" ]; then
  umb_fail "no installation manifest at $MANIFEST"
  umb_detail "run ./install.sh first"
  exit 1
fi
if [ ! -x "$VENV_PY" ]; then
  umb_fail "the virtual environment is missing or broken"
  exit 1
fi
CURRENT_VERSION="$("$VENV_PY" -c 'import umbraseek; print(umbraseek.__version__)' 2>/dev/null || echo unknown)"
umb_ok "installed version: $CURRENT_VERSION"
umb_detail "prefix: $PREFIX"

# ---------------------------------------------------------------------------
# 2. Determine the candidate version
# ---------------------------------------------------------------------------

umb_step "Checking for a newer version"

CANDIDATE_VERSION=""
CANDIDATE_SOURCE=""
if [ -f "$SOURCE_VERSION_FILE" ]; then
  CANDIDATE_VERSION="$("$VENV_PY" - "$SOURCE_VERSION_FILE" <<'PYVER'
import re
import sys
from pathlib import Path
text = Path(sys.argv[1]).read_text()
match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
print(match.group(1) if match else "")
PYVER
)"
  CANDIDATE_SOURCE="$SCRIPT_DIR"
fi

if [ -z "$CANDIDATE_VERSION" ]; then
  umb_warn "no source tree next to this script"
  umb_detail "update.sh updates from the checkout it lives in"
  umb_detail "clone https://github.com/izynu/Umbraseek and run update.sh from there"
  if [ "$CHECK_ONLY" = "1" ]; then
    exit 1
  fi
  exit 1
fi

umb_ok "candidate version: $CANDIDATE_VERSION"
umb_detail "source: $CANDIDATE_SOURCE"

version_gt() {
  # Returns success when $1 is strictly newer than $2, using sort -V.
  [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n1)" = "$1" ]
}

if [ "$CHECK_ONLY" = "1" ]; then
  if version_gt "$CANDIDATE_VERSION" "$CURRENT_VERSION"; then
    printf '\n%san update is available: %s -> %s%s\n' \
      "$UMB_GREEN" "$CURRENT_VERSION" "$CANDIDATE_VERSION" "$UMB_RESET"
    exit 0
  elif [ "$CANDIDATE_VERSION" = "$CURRENT_VERSION" ]; then
    printf '\n%salready up to date (%s)%s\n' "$UMB_GREEN" "$CURRENT_VERSION" "$UMB_RESET"
    exit 0
  else
    printf '\n%sthe checked out source (%s) is older than the installed version (%s)%s\n' \
      "$UMB_YELLOW" "$CANDIDATE_VERSION" "$CURRENT_VERSION" "$UMB_RESET"
    exit 0
  fi
fi

if ! version_gt "$CANDIDATE_VERSION" "$CURRENT_VERSION" && [ "$CANDIDATE_VERSION" != "$CURRENT_VERSION" ]; then
  umb_warn "the candidate ($CANDIDATE_VERSION) is not newer than the installed version ($CURRENT_VERSION)"
  if [ "$ASSUME_YES" = "0" ] && ! umb_confirm "Continue anyway?" n; then
    exit 0
  fi
fi

# ---------------------------------------------------------------------------
# 3. Detect local changes
# ---------------------------------------------------------------------------

umb_step "Checking for local modifications"

LOCAL_CHANGES=0
if [ -d "$APP_ROOT/.git" ] && command -v git >/dev/null 2>&1; then
  if ! git -C "$APP_ROOT" diff --quiet 2>/dev/null; then
    LOCAL_CHANGES=1
    umb_warn "the installed application has uncommitted changes"
  fi
fi
if [ -f "$PREFIX/config/settings.yaml" ]; then
  umb_ok "user configuration will be preserved"
fi
[ "$LOCAL_CHANGES" = "0" ] && umb_ok "no local modifications detected in the application tree"

# ---------------------------------------------------------------------------
# 4. Backup
# ---------------------------------------------------------------------------

umb_step "Backing up the current installation"

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$BACKUP_ROOT/app-$STAMP"
mkdir -p "$BACKUP_ROOT"
if cp -a "$APP_ROOT" "$BACKUP_DIR"; then
  umb_ok "application backed up to $BACKUP_DIR"
else
  umb_fail "could not back up the application; aborting rather than updating without a rollback path"
  exit 1
fi

if [ -f "$PREFIX/data/research.db" ]; then
  DB_BACKUP="$BACKUP_ROOT/research-$STAMP.db"
  "$VENV_PY" - "$PREFIX/data/research.db" "$DB_BACKUP" <<'PYBK' 2>/dev/null && \
    umb_ok "database backed up to $DB_BACKUP" || umb_warn "database backup failed"
import sqlite3
import sys
source = sqlite3.connect(sys.argv[1])
target = sqlite3.connect(sys.argv[2])
try:
    source.backup(target)
finally:
    target.close()
    source.close()
PYBK
fi

# Keep the five most recent application backups.
ls -1dt "$BACKUP_ROOT"/app-* 2>/dev/null | tail -n +6 | while IFS= read -r old; do
  rm -rf -- "$old"
done

# ---------------------------------------------------------------------------
# 5. Stage the new files
# ---------------------------------------------------------------------------

umb_step "Staging the update"

STAGE="$PREFIX/.staging-$STAMP"
rm -rf -- "$STAGE"
mkdir -p "$STAGE"
"$VENV_PY" - "$CANDIDATE_SOURCE" "$STAGE" <<'PYSTAGE'
import shutil
import sys
from pathlib import Path

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
skip = {".git", ".venv", "venv", "__pycache__", "tests", "website", "node_modules", ".pytest_cache"}
count = 0
for item in src.iterdir():
    if item.name in skip:
        continue
    target = dst / item.name
    if item.is_dir():
        shutil.copytree(item, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
    elif item.is_file():
        shutil.copy2(item, target)
    count += 1
print(count)
PYSTAGE
umb_ok "staged $CANDIDATE_VERSION into $STAGE"

# ---------------------------------------------------------------------------
# 6. Validate dependencies
# ---------------------------------------------------------------------------

umb_step "Validating dependencies"

if "$VENV_PY" -m pip install --quiet --upgrade "$STAGE" 2>/tmp/umb-update-pip.log; then
  umb_ok "dependencies resolved"
else
  umb_fail "dependency installation failed; the installed version is unchanged"
  tail -n 10 /tmp/umb-update-pip.log | while IFS= read -r line; do umb_detail "$line"; done
  rm -rf -- "$STAGE"
  exit 1
fi

# ---------------------------------------------------------------------------
# 7. Activate and health check
# ---------------------------------------------------------------------------

umb_step "Activating the new version"

OLD_APP="$BACKUP_DIR"
rm -rf -- "$APP_ROOT"
mv "$STAGE" "$APP_ROOT"
umb_ok "new files activated"

umb_step "Running the post-update health check"

HEALTH_OUT="$(UMBRASEEK_HOME="$PREFIX" "$PREFIX/bin/umbraseek" doctor 2>&1 || true)"
HEALTHY=0
printf '%s' "$HEALTH_OUT" | grep -q "Result: healthy" && HEALTHY=1

if [ "$HEALTHY" = "1" ]; then
  umb_ok "health check passed"
  printf '\n%sUpdated %s -> %s%s\n' "$UMB_GREEN" "$CURRENT_VERSION" "$CANDIDATE_VERSION" "$UMB_RESET"
  printf 'Rollback if needed: ./update.sh --rollback\n'
  umb_summary "Update summary"
  exit 0
fi

# ---------------------------------------------------------------------------
# Automatic rollback
# ---------------------------------------------------------------------------

umb_fail "the new version failed its health check"
printf '%s\n' "$HEALTH_OUT" | tail -n 12 | while IFS= read -r line; do umb_detail "$line"; done
umb_step "Rolling back"

rm -rf -- "$APP_ROOT"
cp -a "$OLD_APP" "$APP_ROOT"
"$VENV_PY" -m pip install --quiet --force-reinstall --no-deps "$APP_ROOT" 2>/dev/null || true

if UMBRASEEK_HOME="$PREFIX" "$PREFIX/bin/umbraseek" version >/dev/null 2>&1; then
  umb_ok "rolled back; the previous version runs again"
else
  umb_fail "rollback did not restore a working command"
  umb_detail "restore manually from $OLD_APP"
fi
umb_summary "Update failed"
exit 1
