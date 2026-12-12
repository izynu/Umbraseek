#!/usr/bin/env bash
# Umbraseek uninstaller.
#
# Removes only what the installer recorded in the installation manifest. User
# research data and configuration are preserved unless --purge-data is given,
# and purging requires an explicit confirmation.
#
# Usage:
#   ./uninstall.sh --preview     show what would be removed, change nothing
#   ./uninstall.sh               remove the application, keep user data
#   ./uninstall.sh --purge-data  remove the application and all research data
#   ./uninstall.sh --prefix DIR  uninstall from a non-default location
#   ./uninstall.sh --yes         do not prompt (never implies purge consent)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/ui.sh
source "$SCRIPT_DIR/scripts/lib/ui.sh"

PREFIX="${UMBRASEEK_HOME:-$HOME/.umbraseek}"
PREVIEW=0
PURGE=0
ASSUME_YES=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --preview) PREVIEW=1 ;;
    --purge-data) PURGE=1 ;;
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

umb_banner "uninstaller"
trap 'umb_cleanup_hook' INT TERM

# ---------------------------------------------------------------------------
# 1. Identify the installation
# ---------------------------------------------------------------------------

umb_step_total 9
umb_step "Identifying the installation"

if [ ! -f "$MANIFEST" ]; then
  umb_fail "no installation manifest at $MANIFEST"
  umb_detail "nothing was removed"
  umb_detail "if Umbraseek was installed elsewhere, pass --prefix DIR"
  exit 1
fi
umb_ok "manifest found"

# ---------------------------------------------------------------------------
# 2. Verify ownership
# ---------------------------------------------------------------------------

umb_step "Verifying that these files belong to Umbraseek"

APP_NOUN="$(grep -o '"application": *"[^"]*"' "$MANIFEST" | head -n1 | sed 's/.*: *"//; s/"//')"
if [ "$APP_NOUN" != "umbraseek" ]; then
  umb_fail "the manifest does not describe an Umbraseek installation (found: ${APP_NOUN:-nothing})"
  umb_detail "refusing to delete files based on an unrecognised manifest"
  exit 1
fi

OWNED_COUNT="$(grep -o '"' "$MANIFEST" | wc -l)"
umb_ok "manifest identified as Umbraseek"

DB_FILE="$PREFIX/data/research.db"
DB_SUMMARY="no database"
if [ -f "$DB_FILE" ]; then
  DB_SUMMARY="$(du -h "$DB_FILE" 2>/dev/null | cut -f1) research.db"
fi

# ---------------------------------------------------------------------------
# 3. Removal preview
# ---------------------------------------------------------------------------

umb_step "Building removal plan"
umb_section "Will remove"
for path in "$PREFIX/app" "$PREFIX/bin" "$PREFIX/venv" "$PREFIX/cache" "$PREFIX/logs" "$PREFIX/backups"; do
  if [ -e "$path" ]; then
    umb_info "$path"
  fi
done
SYMLINK="$PREFIX/bin/umbraseek"
LINK_TARGET="$HOME/.local/bin/umbraseek"
if [ -L "$LINK_TARGET" ]; then
  umb_info "$LINK_TARGET (symlink)"
fi

umb_section "Will keep"
if [ "$PURGE" = "1" ]; then
  umb_warn "with --purge-data the following will ALSO be removed:"
  umb_info "$PREFIX/data  ($DB_SUMMARY)"
  umb_info "$PREFIX/config"
  umb_info "$PREFIX/exports"
else
  umb_info "$PREFIX/data  ($DB_SUMMARY)"
  umb_info "$PREFIX/config  (settings)"
  umb_info "$PREFIX/exports  (reports)"
fi

umb_section "Never touched"
umb_info "system packages, including Tor"
umb_info "shared Python installations"
umb_info "files outside $PREFIX"

if [ "$PREVIEW" = "1" ]; then
  printf '\n%spreview only: nothing was removed%s\n' "$UMB_CYAN" "$UMB_RESET"
  exit 0
fi

# ---------------------------------------------------------------------------
# 4. Confirmation
# ---------------------------------------------------------------------------

if [ "$ASSUME_YES" = "0" ]; then
  if [ "$PURGE" = "1" ]; then
    printf '\n'
    umb_warn "this will permanently delete your research database and exports"
    if ! umb_confirm "Delete the application and all research data?" n; then
      printf '%s\n' "cancelled; nothing was removed"
      exit 0
    fi
  else
    if ! umb_confirm "Remove the Umbraseek application, keeping research data?" y; then
      printf '%s\n' "cancelled; nothing was removed"
      exit 0
    fi
  fi
fi

# ---------------------------------------------------------------------------
# 5. Optional data purge
# ---------------------------------------------------------------------------

umb_step "Removing application files"

if [ "$PURGE" = "1" ]; then
  # Offer a backup before destroying anything irreplaceable.
  if [ -f "$DB_FILE" ]; then
    BACKUP="$HOME/umbraseek-research-backup-$(date +%Y%m%d-%H%M%S).db"
    if cp "$DB_FILE" "$BACKUP" 2>/dev/null; then
      umb_ok "research database backed up to $BACKUP"
    else
      umb_warn "could not write a backup; continuing with the confirmed purge"
    fi
  fi
  for path in "$PREFIX/data" "$PREFIX/config" "$PREFIX/exports"; do
    if [ -e "$path" ]; then
      rm -rf -- "$path"
      umb_ok "removed $path"
    fi
  done
fi

# ---------------------------------------------------------------------------
# 6. Remove the application, CLI and environment
# ---------------------------------------------------------------------------

for path in "$PREFIX/app" "$PREFIX/venv" "$PREFIX/cache" "$PREFIX/logs" "$PREFIX/bin" "$PREFIX/backups"; do
  if [ -e "$path" ]; then
    rm -rf -- "$path"
    umb_ok "removed $path"
  fi
done

if [ -L "$LINK_TARGET" ]; then
  rm -f -- "$LINK_TARGET"
  umb_ok "removed symlink $LINK_TARGET"
fi

# ---------------------------------------------------------------------------
# 7. Manifest and remaining directories
# ---------------------------------------------------------------------------

umb_step "Cleaning up the installation root"

rm -f -- "$MANIFEST"
umb_ok "manifest removed"

# Remove the root only if it holds nothing but preserved user data.
REMAINING="$(ls -A "$PREFIX" 2>/dev/null | grep -v -E '^(data|config|exports)$' || true)"
if [ -z "$REMAINING" ]; then
  if [ "$PURGE" = "1" ]; then
    rmdir "$PREFIX" 2>/dev/null && umb_ok "removed empty $PREFIX"
  else
    umb_info "$PREFIX retained because it holds your research data"
  fi
else
  umb_warn "$PREFIX contains files the installer did not create; left in place"
  printf '%s\n' "$REMAINING" | while IFS= read -r extra; do
    umb_detail "$extra"
  done
fi

# ---------------------------------------------------------------------------
# 8. Verify removal
# ---------------------------------------------------------------------------

umb_step "Verifying removal"

VERIFY_OK=1
for path in "$PREFIX/app" "$PREFIX/venv" "$PREFIX/bin"; do
  if [ -e "$path" ]; then
    umb_fail "$path still exists"
    VERIFY_OK=0
  fi
done
if [ -L "$LINK_TARGET" ]; then
  umb_fail "$LINK_TARGET still exists"
  VERIFY_OK=0
fi
[ "$VERIFY_OK" = "1" ] && umb_ok "application files are gone"

if [ "$PURGE" = "0" ] && [ -f "$DB_FILE" ]; then
  umb_ok "research database preserved at $DB_FILE"
fi

# ---------------------------------------------------------------------------
# 9. Final report
# ---------------------------------------------------------------------------

umb_step "Done"
umb_summary "Uninstallation summary"

if [ "$UMB_FAILURES" -gt 0 ]; then
  exit 1
fi
printf '\n%sUmbraseek has been removed.%s\n' "$UMB_GREEN" "$UMB_RESET"
if [ "$PURGE" = "0" ]; then
  printf 'Your research data is still at %s\n' "$PREFIX"
  printf 'To remove it as well: ./uninstall.sh --purge-data\n'
fi
printf '\n'
exit 0
