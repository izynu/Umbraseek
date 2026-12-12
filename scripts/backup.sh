#!/usr/bin/env bash
# Back up the research database and configuration.
#
# Default output goes to the installation's backups directory. The database is
# copied with SQLite's online backup API so a running dashboard does not
# produce a torn file.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/ui.sh
source "$SCRIPT_DIR/lib/ui.sh"

PREFIX="${UMBRASEEK_HOME:-$HOME/.umbraseek}"
DEST="${1:-$PREFIX/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"

umb_banner "backup"
umb_step_total 3

umb_step "Locating data"
DB="$PREFIX/data/research.db"
PY="$PREFIX/venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"
if [ ! -f "$DB" ]; then
  umb_fail "no research database at $DB"
  exit 1
fi
umb_ok "database: $DB ($(du -h "$DB" | cut -f1))"

umb_step "Writing backup"
mkdir -p "$DEST"
OUT="$DEST/research-$STAMP.db"
"$PY" - "$DB" "$OUT" <<'PYBK'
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
umb_ok "database copied to $OUT"

if [ -f "$PREFIX/config/settings.yaml" ]; then
  cp "$PREFIX/config/settings.yaml" "$DEST/settings-$STAMP.yaml"
  umb_ok "settings copied to $DEST/settings-$STAMP.yaml"
fi

umb_step "Verifying backup"
if "$PY" - "$OUT" <<'PYCHECK'
import sqlite3
import sys
conn = sqlite3.connect(sys.argv[1])
try:
    row = conn.execute("PRAGMA integrity_check").fetchone()
    sessions = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
finally:
    conn.close()
print(f"{row[0]} ({sessions} sessions)")
sys.exit(0 if row[0] == "ok" else 1)
PYCHECK
then
  :
else
  umb_fail "backup failed its integrity check"
  exit 1
fi
umb_ok "backup verified"

umb_summary "Backup summary"
printf '\nBackup written to %s\n' "$OUT"
