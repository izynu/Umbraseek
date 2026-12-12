#!/usr/bin/env bash
# Umbraseek installer.
#
# Installs into a self-contained directory with its own virtual environment.
# Never installs Python packages globally, never touches system Tor, and never
# claims success unless the installed application passes its own doctor check.
#
# Usage:
#   ./install.sh                 interactive install
#   ./install.sh --yes           accept defaults
#   ./install.sh --prefix DIR    install root (default: ~/.umbraseek)
#   ./install.sh --no-tor        skip the Tor availability check
#   ./install.sh --plain         no colour, no animation
#   ./install.sh --verbose       show subprocess output

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/ui.sh
source "$SCRIPT_DIR/scripts/lib/ui.sh"

PREFIX="${UMBRASEEK_HOME:-$HOME/.umbraseek}"
ASSUME_YES=0
SKIP_TOR=0
MIN_PYTHON="3.10"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes|-y) ASSUME_YES=1 ;;
    --prefix=*) PREFIX="${1#*=}" ;;
    --prefix)
      shift
      if [ "$#" -eq 0 ]; then
        printf '%s\n' "--prefix requires a directory" >&2
        exit 2
      fi
      PREFIX="$1"
      ;;
    --no-tor) SKIP_TOR=1 ;;
    --plain) UMBRASEEK_PLAIN=1 ;;
    --verbose) UMBRASEEK_VERBOSE=1 ;;
    -h|--help)
      sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      printf 'unknown option: %s\n' "$1" >&2
      exit 2 ;;
  esac
  shift
done

PREFIX="${PREFIX/#\~/$HOME}"
LOG_DIR="$PREFIX/logs"
mkdir -p "$LOG_DIR"
UMBRASEEK_LOG_FILE="$LOG_DIR/install-$(date +%Y%m%d-%H%M%S).log"
trap 'umb_cleanup_hook' INT TERM

if [ "$UMBRASEEK_PLAIN" = "1" ]; then
  UMB_RESET="" UMB_BOLD="" UMB_DIM="" UMB_RED="" UMB_GREEN="" UMB_YELLOW=""
  UMB_BLUE="" UMB_CYAN="" UMB_WHITE="" UMB_GREY="" UMB_ANIMATE=0
fi

umb_banner "installer"
umb_log "install started: prefix=$PREFIX"

# ---------------------------------------------------------------------------
# 1. Operating system detection
# ---------------------------------------------------------------------------

umb_step_total 14
umb_step "Detecting operating system"

OS_ID="unknown"
OS_NAME="unknown"
OS_LIKE=""
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  OS_ID="${ID:-unknown}"
  OS_NAME="${PRETTY_NAME:-$OS_ID}"
  OS_LIKE="${ID_LIKE:-}"
fi

SUPPORTED=0
case "$OS_ID" in
  kali|debian|ubuntu) SUPPORTED=1 ;;
esac
case "$OS_LIKE" in
  *debian*|*ubuntu*) SUPPORTED=1 ;;
esac

umb_ok "$OS_NAME"
if [ "$SUPPORTED" = "1" ]; then
  umb_detail "supported distribution family"
else
  umb_warn "this distribution is not in the tested set (Kali, Debian, Ubuntu)"
  umb_detail "installation will continue, but package hints may be wrong"
fi

# ---------------------------------------------------------------------------
# 2. Environment checks
# ---------------------------------------------------------------------------

umb_step "Checking environment"

if [ "$(id -u)" -eq 0 ]; then
  umb_warn "running as root"
  umb_detail "a per-user install is safer; the installer will still write only under $PREFIX"
fi

FREE_KB="$(df -Pk "$PREFIX" 2>/dev/null | awk 'NR==2 {print $4}')"
FREE_KB="${FREE_KB:-0}"
if [ "$FREE_KB" -lt 204800 ]; then
  umb_warn "less than 200 MB free under $PREFIX ($((FREE_KB / 1024)) MB available)"
else
  umb_ok "disk space: $((FREE_KB / 1024)) MB available"
fi

# ---------------------------------------------------------------------------
# 3. Python detection
# ---------------------------------------------------------------------------

umb_step "Locating Python $MIN_PYTHON or newer"

PYTHON=""
for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" 2>/dev/null; then
      PYTHON="$(command -v "$candidate")"
      break
    fi
  fi
done

if [ -z "$PYTHON" ]; then
  umb_fail "no Python $MIN_PYTHON or newer found"
  umb_detail "on Debian/Ubuntu: sudo apt install python3 python3-venv"
  umb_summary "Installation failed"
  exit 1
fi
PY_VERSION="$("$PYTHON" -c 'import platform; print(platform.python_version())')"
umb_ok "Python $PY_VERSION at $PYTHON"

if ! "$PYTHON" -c "import venv" 2>/dev/null; then
  umb_fail "the venv module is missing"
  umb_detail "on Debian/Ubuntu: sudo apt install python3-venv"
  umb_summary "Installation failed"
  exit 1
fi
umb_ok "venv module available"

# ---------------------------------------------------------------------------
# 4. Tor availability
# ---------------------------------------------------------------------------

umb_step "Checking Tor availability"

TOR_BINARY=""
TOR_LISTENING=0
if command -v tor >/dev/null 2>&1; then
  TOR_BINARY="$(command -v tor)"
  umb_ok "tor binary: $TOR_BINARY"
else
  umb_warn "no tor binary on PATH"
  umb_detail "onion providers need Tor; clearnet access does not"
fi

if (exec 3<>/dev/tcp/127.0.0.1/9050) 2>/dev/null; then
  TOR_LISTENING=1
  umb_ok "a Tor SOCKS listener is running on 127.0.0.1:9050"
else
  umb_info "no Tor SOCKS listener on 127.0.0.1:9050"
  if [ "$SKIP_TOR" = "0" ]; then
    umb_detail "start Tor with: sudo systemctl start tor"
    umb_detail "or point the application at a Tor binary in Settings > Tor"
  fi
fi

if [ -z "$TOR_BINARY" ] && [ "$TOR_LISTENING" = "0" ]; then
  umb_warn "Umbraseek will install, but onion search will report unavailable until Tor runs"
fi

# ---------------------------------------------------------------------------
# 5. Prepare install root
# ---------------------------------------------------------------------------

umb_step "Preparing $PREFIX"

mkdir -p "$PREFIX"/{app,config,data,exports,logs,cache,backups,venv}
umb_ok "directory layout created"

MANIFEST="$PREFIX/install-manifest.json"
PREVIOUS_INSTALL=0
if [ -f "$MANIFEST" ]; then
  PREVIOUS_INSTALL=1
  umb_info "an existing installation was found; it will be upgraded in place"
  umb_detail "settings under $PREFIX/config are preserved"
fi

# ---------------------------------------------------------------------------
# 6. Copy the application
# ---------------------------------------------------------------------------

umb_step "Installing application files"

APP_ROOT="$PREFIX/app"
if [ -d "$APP_ROOT/src/umbraseek" ] && [ "$PREVIOUS_INSTALL" = "1" ]; then
  BACKUP="$PREFIX/backups/app-$(date +%Y%m%d-%H%M%S)"
  mv "$APP_ROOT" "$BACKUP"
  umb_detail "previous application moved to $BACKUP"
fi
mkdir -p "$APP_ROOT"
"$PYTHON" - "$SCRIPT_DIR" "$APP_ROOT" <<'PYCOPY'
import shutil
import sys
from pathlib import Path

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
skip_dirs = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", "website"}
for item in src.iterdir():
    if item.name in skip_dirs:
        continue
    target = dst / item.name
    if item.is_dir():
        shutil.copytree(item, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
    else:
        shutil.copy2(item, target)
PYCOPY
umb_ok "application copied to $APP_ROOT"

# ---------------------------------------------------------------------------
# 7. Virtual environment
# ---------------------------------------------------------------------------

umb_step "Creating virtual environment"

VENV="$PREFIX/venv"
if [ -x "$VENV/bin/python" ]; then
  umb_info "existing virtual environment reused"
else
  if umb_run "python -m venv" "$PYTHON" -m venv "$VENV"; then
    :
  else
    umb_fail "could not create a virtual environment"
    umb_summary "Installation failed"
    exit 1
  fi
fi
VENV_PY="$VENV/bin/python"
umb_ok "interpreter: $($VENV_PY -c 'import sys; print(sys.executable)')"

# ---------------------------------------------------------------------------
# 8. Install dependencies
# ---------------------------------------------------------------------------

umb_step "Installing Python dependencies"

if umb_run "upgrading pip" "$VENV_PY" -m pip install --quiet --upgrade pip; then :; fi
if umb_run "installing umbraseek and dependencies" \
    "$VENV_PY" -m pip install --quiet "$APP_ROOT"; then
  :
else
  umb_fail "dependency installation failed"
  umb_detail "check network access to PyPI, then rerun ./install.sh"
  umb_summary "Installation failed"
  exit 1
fi

if ! "$VENV_PY" -c "import umbraseek" >/dev/null 2>&1; then
  umb_fail "the package does not import after installation"
  umb_summary "Installation failed"
  exit 1
fi
umb_ok "package imports cleanly"

# ---------------------------------------------------------------------------
# 9. Configuration
# ---------------------------------------------------------------------------

umb_step "Writing configuration"

CONFIG_FILE="$PREFIX/config/settings.yaml"
if [ -f "$CONFIG_FILE" ]; then
  umb_info "existing settings preserved"
else
  UMBRASEEK_HOME="$PREFIX" "$VENV_PY" - "$PREFIX" <<'PYCFG'
import sys
from pathlib import Path
home = Path(sys.argv[1])
sys.path.insert(0, str(home / "app" / "src"))
from umbraseek.config.settings import Settings
settings = Settings()
settings.save()
print(settings.config_path)
PYCFG
  umb_ok "default settings written"
fi

# ---------------------------------------------------------------------------
# 10. Database initialisation
# ---------------------------------------------------------------------------

umb_step "Initialising database"

if UMBRASEEK_HOME="$PREFIX" "$VENV_PY" - "$PREFIX" <<'PYDB' >/dev/null 2>&1
import sys
from pathlib import Path
home = Path(sys.argv[1])
sys.path.insert(0, str(home / "app" / "src"))
from umbraseek.config.settings import Settings
from umbraseek.database import Database
settings = Settings()
settings.ensure_dirs()
db = Database(settings.db_path)
ok, detail = db.integrity_check()
db.close()
sys.exit(0 if ok else 1)
PYDB
then
  umb_ok "database created and verified"
else
  umb_fail "database initialisation failed"
  umb_summary "Installation failed"
  exit 1
fi

# ---------------------------------------------------------------------------
# 11. CLI registration
# ---------------------------------------------------------------------------

umb_step "Registering the umbraseek command"

BIN_DIR="$PREFIX/bin"
mkdir -p "$BIN_DIR"
cat >"$BIN_DIR/umbraseek" <<EOF
#!/usr/bin/env bash
# Umbraseek launcher generated by install.sh.
export UMBRASEEK_HOME="$PREFIX"
exec "$VENV_PY" -m umbraseek "\$@"
EOF
chmod +x "$BIN_DIR/umbraseek"
umb_ok "launcher: $BIN_DIR/umbraseek"

LINK_TARGET="$HOME/.local/bin"
LINK_CREATED=0
if [ -d "$LINK_TARGET" ] && [ -w "$LINK_TARGET" ]; then
  ln -sf "$BIN_DIR/umbraseek" "$LINK_TARGET/umbraseek"
  LINK_CREATED=1
  umb_ok "symlinked into $LINK_TARGET"
  case ":$PATH:" in
    *":$LINK_TARGET:"*) ;;
    *) umb_detail "$LINK_TARGET is not on PATH; add it to use the bare command" ;;
  esac
else
  umb_info "add $BIN_DIR to PATH to use the bare command"
fi

# ---------------------------------------------------------------------------
# 12. Installation manifest
# ---------------------------------------------------------------------------

umb_step "Recording installation manifest"

"$VENV_PY" - "$PREFIX" "$BIN_DIR/umbraseek" "$LINK_CREATED" "$LINK_TARGET" <<'PYMAN'
import json
import sys
from pathlib import Path

prefix = Path(sys.argv[1])
launcher = Path(sys.argv[2])
linked = sys.argv[3] == "1"
link_dir = Path(sys.argv[4])

owned = []
for sub in ("app", "bin", "config", "data", "exports", "logs", "cache", "backups", "venv"):
    owned.append(str(prefix / sub))
if linked:
    owned.append(str(link_dir / "umbraseek"))

manifest = {
    "application": "umbraseek",
    "format": 1,
    "prefix": str(prefix),
    "launcher": str(launcher),
    "symlink": str(link_dir / "umbraseek") if linked else None,
    "user_data": [str(prefix / "data"), str(prefix / "config"), str(prefix / "exports")],
    "owned_paths": owned,
}
(prefix / "install-manifest.json").write_text(json.dumps(manifest, indent=2))
PYMAN
umb_ok "manifest written"

# ---------------------------------------------------------------------------
# 13. Diagnostics
# ---------------------------------------------------------------------------

umb_step "Running diagnostics"

DOCTOR_OUTPUT="$("$BIN_DIR/umbraseek" doctor 2>&1)" || true
DOCTOR_STATUS=$?
if printf '%s' "$DOCTOR_OUTPUT" | grep -q "Result: healthy"; then
  umb_ok "self check passed"
else
  umb_fail "self check reported problems"
  printf '%s\n' "$DOCTOR_OUTPUT" | sed 's/^/      /' | tail -n 12
fi

# ---------------------------------------------------------------------------
# 14. Health verification and summary
# ---------------------------------------------------------------------------

umb_step "Verifying the installed command"

if "$BIN_DIR/umbraseek" version >/dev/null 2>&1; then
  umb_ok "umbraseek version: $("$BIN_DIR/umbraseek" version | head -n1)"
else
  umb_fail "the installed command does not run"
fi

umb_summary "Installation summary"

if [ "$UMB_FAILURES" -gt 0 ]; then
  printf '\n%sinstallation completed with failures%s\n' "$UMB_RED" "$UMB_RESET"
  printf 'log: %s\n' "$UMBRASEEK_LOG_FILE"
  exit 1
fi

printf '\n'
printf '%sUmbraseek is installed.%s\n' "$UMB_GREEN" "$UMB_RESET"
printf '  \n'
printf '  Start the interactive picker:\n'
printf '    %s%s%s\n' "$UMB_BOLD" "$BIN_DIR/umbraseek" "$UMB_RESET"
if [ "$LINK_CREATED" = "1" ]; then
  printf '    %sumbraseek%s\n' "$UMB_BOLD" "$UMB_RESET"
fi
printf '  \n'
printf '  Start the local dashboard:\n'
printf '    %sumbraseek dashboard%s\n' "$UMB_BOLD" "$UMB_RESET"
printf '  \n'
printf '  Uninstall:\n'
printf '    %s./uninstall.sh --preview%s\n' "$UMB_BOLD" "$UMB_RESET"
if [ "$TOR_LISTENING" = "0" ]; then
  printf '  \n'
  printf '  %sTor is not running.%s Onion providers will report unavailable\n' "$UMB_YELLOW" "$UMB_RESET"
  printf '  until you start Tor: %ssudo systemctl start tor%s\n' "$UMB_BOLD" "$UMB_RESET"
fi
printf '  \n'
printf '  Install log: %s\n\n' "$UMBRASEEK_LOG_FILE"
umb_log "install finished"
exit 0
