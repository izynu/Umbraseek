#!/usr/bin/env bash
# Collect a diagnostic bundle for issue reports.
# Writes a directory the user can inspect and attach selectively. No research
# content is copied: only configuration shape, versions and health output.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/ui.sh
source "$SCRIPT_DIR/lib/ui.sh"

PREFIX="${UMBRASEEK_HOME:-$HOME/.umbraseek}"
OUT="${1:-$PWD/umbraseek-diagnostics-$(date +%Y%m%d-%H%M%S)}"

umb_banner "diagnostics"
mkdir -p "$OUT"

umb_step "Collecting environment"
{
  echo "date: $(date -Iseconds)"
  echo "host kernel: $(uname -srm)"
  if [ -r /etc/os-release ]; then . /etc/os-release; echo "distribution: ${PRETTY_NAME:-unknown}"; fi
  echo "shell: ${SHELL:-unknown}"
  echo "terminal: ${TERM:-unknown}"
  echo "python: $(command -v python3 || echo missing) $(python3 --version 2>&1 || true)"
  echo "tor binary: $(command -v tor || echo missing)"
  echo "tor socks: $( (exec 3<>/dev/tcp/127.0.0.1/9050) 2>/dev/null && echo listening || echo not-listening)"
} >"$OUT/environment.txt"
umb_ok "environment.txt"

umb_step "Collecting installation state"
{
  echo "prefix: $PREFIX"
  if [ -f "$PREFIX/install-manifest.json" ]; then
    cat "$PREFIX/install-manifest.json"
  else
    echo "no installation manifest"
  fi
} >"$OUT/installation.txt"
umb_ok "installation.txt"

umb_step "Collecting application version"
VERSION_OUT="$(UMBRASEEK_HOME="$PREFIX" "$PREFIX/bin/umbraseek" version 2>&1 || echo "command failed")"
printf '%s\n' "$VERSION_OUT" >"$OUT/version.txt"
umb_ok "version.txt"

umb_step "Running health checks"
UMBRASEEK_HOME="$PREFIX" "$PREFIX/bin/umbraseek" doctor >"$OUT/doctor.txt" 2>&1 || true
umb_ok "doctor.txt"

umb_step "Collecting configuration shape"
if [ -f "$PREFIX/config/settings.yaml" ]; then
  # Settings hold no credentials by default, but paths are redacted anyway.
  sed -E 's#(/home/[^/ ]+|/root)#<home>#g' "$PREFIX/config/settings.yaml" >"$OUT/settings-redacted.yaml"
  umb_ok "settings-redacted.yaml"
else
  umb_info "no settings file to collect"
fi

umb_step "Collecting recent logs"
mkdir -p "$OUT/logs"
for log in "$PREFIX"/logs/*.log; do
  [ -f "$log" ] || continue
  tail -n 200 "$log" | sed -E 's#(/home/[^/ ]+|/root)#<home>#g' >"$OUT/logs/$(basename "$log")"
done
umb_ok "logs (last 200 lines each)"

umb_step "Writing manifest of collected files"
( cd "$OUT" && find . -type f ! -name 'CONTENTS' -printf '%P\n' | sort > CONTENTS )

umb_summary "Diagnostics summary"
printf '\nBundle written to %s\n' "$OUT"
printf 'Review the files before sharing; they describe your installation, not your research.\n'
