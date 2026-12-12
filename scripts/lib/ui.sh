#!/usr/bin/env bash
# Umbraseek shell UI library.
#
# Sourced by install.sh, update.sh and uninstall.sh so all three look and behave
# identically. Everything degrades gracefully: colours are disabled when the
# terminal does not support them or NO_COLOR is set, and animation is disabled
# when stdout is not a TTY.

# Guard against double-sourcing.
if [ -n "${UMBRASEEK_UI_LOADED:-}" ]; then
  return 0 2>/dev/null || exit 0
fi
UMBRASEEK_UI_LOADED=1

# --- capability detection ---------------------------------------------------

_umb_is_tty() { [ -t 1 ]; }

_umb_supports_color() {
  [ -n "${NO_COLOR:-}" ] && return 1
  [ "${UMBRASEEK_PLAIN:-0}" = "1" ] && return 1
  _umb_is_tty || return 1
  case "${TERM:-dumb}" in
    dumb|"") return 1 ;;
  esac
  return 0
}

if _umb_supports_color; then
  UMB_RESET=$'\033[0m'
  UMB_BOLD=$'\033[1m'
  UMB_DIM=$'\033[2m'
  UMB_RED=$'\033[31m'
  UMB_GREEN=$'\033[32m'
  UMB_YELLOW=$'\033[33m'
  UMB_BLUE=$'\033[34m'
  UMB_CYAN=$'\033[36m'
  UMB_WHITE=$'\033[97m'
  UMB_GREY=$'\033[90m'
  UMB_BG_BLUE=$'\033[44m'
  UMB_ANIMATE=1
  _umb_is_tty || UMB_ANIMATE=0
else
  UMB_RESET="" UMB_BOLD="" UMB_DIM="" UMB_RED="" UMB_GREEN="" UMB_YELLOW=""
  UMB_BLUE="" UMB_CYAN="" UMB_WHITE="" UMB_GREY="" UMB_BG_BLUE=""
  UMB_ANIMATE=0
fi

# --- global state -----------------------------------------------------------

UMB_SCRIPT_NAME="$(basename "${0:-umbraseek}")"
UMB_START_TS="$(date +%s)"
UMB_STEP=0
UMB_STEP_TOTAL=0
UMB_FAILURES=0
UMB_WARNINGS=0
UMB_LOG_FILE="${UMBRASEEK_LOG_FILE:-}"

# --- primitives -------------------------------------------------------------

umb_now() { date +"%H:%M:%S"; }

umb_elapsed() {
  local now
  now="$(date +%s)"
  local secs=$((now - UMB_START_TS))
  printf '%02d:%02d:%02d' $((secs / 3600)) $(((secs % 3600) / 60)) $((secs % 60))
}

umb_rule() {
  local width="${1:-64}"
  local i line=""
  for ((i = 0; i < width; i++)); do line+="─"; done
  printf '%s%s%s\n' "$UMB_DIM" "$line" "$UMB_RESET"
}

umb_banner() {
  local version="${1:-}"
  printf '\n'
  printf '%s' "$UMB_CYAN"
  cat <<'BANNER'
 _   _ __  __ ____  ____      _    ____  _____ _____ _  __
| | | |  \/  | __ )|  _ \    / \  / ___|| ____| ____| |/ /
| | | | |\/| |  _ \| |_) |  / _ \ \___ \|  _| |  _| | ' /
| |_| | |  | | |_) |  _ <  / ___ \ ___) | |___| |___| . \
 \___/|_|  |_|____/|_| \_\/_/   \_\____/|_____|_____|_|\_\
BANNER
  printf '%s' "$UMB_RESET"
  printf '%s  Topic-based search. Verified discovery.%s\n' "$UMB_GREY" "$UMB_RESET"
  if [ -n "$version" ]; then
    printf '%s  %s v%s%s\n' "$UMB_GREY" "$UMB_SCRIPT_NAME" "$version" "$UMB_RESET"
  fi
  printf '\n'
}

umb_heading() {
  printf '\n%s%s%s\n' "$UMB_BOLD$UMB_WHITE" "$1" "$UMB_RESET"
  umb_rule
}

umb_section() {
  printf '\n%s%s%s\n' "$UMB_BOLD$UMB_CYAN" "$1" "$UMB_RESET"
}

umb_step() {
  UMB_STEP=$((UMB_STEP + 1))
  local label="$1"
  if [ "$UMB_STEP_TOTAL" -gt 0 ]; then
    local shown=$UMB_STEP
    [ "$shown" -gt "$UMB_STEP_TOTAL" ] && shown=$UMB_STEP_TOTAL
    printf '%s[%d/%d]%s %s\n' "$UMB_GREY" "$shown" "$UMB_STEP_TOTAL" "$UMB_RESET" "$label"
  else
    printf '%s[%d]%s %s\n' "$UMB_GREY" "$UMB_STEP" "$UMB_RESET" "$label"
  fi
}

umb_step_total() { UMB_STEP_TOTAL="$1"; }

umb_ok() {
  printf '  %s✓%s %s\n' "$UMB_GREEN" "$UMB_RESET" "$1"
}

umb_info() {
  printf '  %s·%s %s\n' "$UMB_GREY" "$UMB_RESET" "$1"
}

umb_warn() {
  UMB_WARNINGS=$((UMB_WARNINGS + 1))
  printf '  %s!%s %s\n' "$UMB_YELLOW" "$UMB_RESET" "$1"
}

umb_fail() {
  UMB_FAILURES=$((UMB_FAILURES + 1))
  printf '  %s✗%s %s\n' "$UMB_RED" "$UMB_RESET" "$1"
}

umb_detail() {
  printf '      %s%s%s\n' "$UMB_GREY" "$1" "$UMB_RESET"
}

umb_log() {
  # Secrets must never reach this function. The caller is responsible for
  # filtering; this only strips obvious token shapes as a backstop.
  local msg="$*"
  msg="$(printf '%s' "$msg" | sed -E 's/(token|password|secret|key)=[^ ]+/\1=<redacted>/gi')"
  if [ -n "$UMB_LOG_FILE" ]; then
    printf '%s %s\n' "$(umb_now)" "$msg" >>"$UMB_LOG_FILE" 2>/dev/null || true
  fi
  if [ "${UMBRASEEK_VERBOSE:-0}" = "1" ]; then
    printf '%s  %s %s%s\n' "$UMB_DIM" "$(umb_now)" "$msg" "$UMB_RESET"
  fi
}

# Run a command, show a spinner, and report pass/fail. Output is captured and
# only shown on failure, so a clean install stays readable.
umb_run() {
  local label="$1"
  shift
  local log
  log="$(mktemp)"
  if [ "$UMB_ANIMATE" = "1" ]; then
    "$@" >"$log" 2>&1 &
    local pid=$!
    local frames='|/-\'
    local i=0
    while kill -0 "$pid" 2>/dev/null; do
      i=$(( (i + 1) % 4 ))
      printf '\r  %s%s%s %s' "$UMB_CYAN" "${frames:$i:1}" "$UMB_RESET" "$label"
      sleep 0.12
    done
    wait "$pid"
    local status=$?
    printf '\r\033[K'
  else
    "$@" >"$log" 2>&1
    local status=$?
  fi
  if [ "$status" -eq 0 ]; then
    umb_ok "$label"
  else
    umb_fail "$label"
    while IFS= read -r line; do
      umb_detail "$line"
    done < <(tail -n 12 "$log")
  fi
  umb_log "$label -> exit $status"
  rm -f "$log"
  return "$status"
}

umb_progress() {
  local current="$1" total="$2" label="${3:-}"
  [ "$total" -le 0 ] && return 0
  local width=32 filled
  filled=$((current * width / total))
  [ "$filled" -gt "$width" ] && filled=$width
  local bar="" i
  for ((i = 0; i < width; i++)); do
    if [ "$i" -lt "$filled" ]; then bar+="█"; else bar+="░"; fi
  done
  printf '  %s%s%s %d/%d %s\n' "$UMB_CYAN" "$bar" "$UMB_RESET" "$current" "$total" "$label"
}

umb_timer() {
  printf '  %selapsed %s%s\n' "$UMB_GREY" "$(umb_elapsed)" "$UMB_RESET"
}

umb_confirm() {
  local prompt="$1"
  local default="${2:-n}"
  local suffix="[y/N]"
  [ "$default" = "y" ] && suffix="[Y/n]"
  if [ ! -t 0 ]; then
    umb_warn "no terminal available for confirmation; assuming no"
    return 1
  fi
  printf '%s%s%s %s ' "$UMB_BOLD" "$prompt" "$UMB_RESET" "$suffix"
  local answer
  read -r answer
  answer="${answer:-$default}"
  case "$answer" in
    y|Y|yes|YES) return 0 ;;
    *) return 1 ;;
  esac
}

umb_require_tty() {
  if [ ! -t 0 ]; then
    printf '%s\n' "this script needs an interactive terminal for confirmation." >&2
    printf '%s\n' "run with --yes to accept the default non-interactively." >&2
    return 1
  fi
  return 0
}

umb_summary() {
  local label="${1:-Summary}"
  printf '\n'
  umb_rule
  printf '%s%s%s\n' "$UMB_BOLD" "$label" "$UMB_RESET"
  printf '  elapsed:  %s\n' "$(umb_elapsed)"
  if [ "$UMB_WARNINGS" -gt 0 ]; then
    printf '  warnings: %s%d%s\n' "$UMB_YELLOW" "$UMB_WARNINGS" "$UMB_RESET"
  fi
  if [ "$UMB_FAILURES" -gt 0 ]; then
    printf '  failures: %s%d%s\n' "$UMB_RED" "$UMB_FAILURES" "$UMB_RESET"
  else
    printf '  failures: %s0%s\n' "$UMB_GREEN" "$UMB_RESET"
  fi
}

umb_cleanup_hook() {
  printf '\n%sinterrupted%s\n' "$UMB_YELLOW" "$UMB_RESET"
  exit 130
}
