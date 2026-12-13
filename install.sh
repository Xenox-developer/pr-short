#!/bin/sh
# Compatibility entry point for existing Codex installations.
set -eu
export CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
exec python3 -B "$(dirname "$0")/install.py" --target codex "$@"
