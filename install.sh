#!/bin/bash
# Keep packages and the user's settings outside the skill directory.
set -eu
cd "$(dirname "$0")"
export CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
dst="$CODEX_HOME/skills/pr-short"
state="$CODEX_HOME/pr-short"
if [ -e "$dst" ] || [ -L "$dst" ]; then
  echo "An installation already exists at $dst. Move it aside before reinstalling." >&2
  exit 1
fi
if [ "$(uname -s)" != Darwin ]; then
  echo 'This installer targets macOS.' >&2
  exit 1
fi
for tool in python3 git node npm ffmpeg ffprobe say curl; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11+ required")'
node -e 'if (Number(process.versions.node.split(".")[0]) < 20) throw Error("Node 20+ required")'
mkdir -p "$state" "$CODEX_HOME/skills"
python3 -m venv "$state/python"
"$state/python/bin/python3" -m pip install --disable-pip-version-check -r requirements.txt
npm install --prefix "$state/runtime" --ignore-scripts --no-audit --no-fund --save-exact three@0.187.0 playwright@1.62.1
scripts/short models
scripts/short doctor
tmp="$(mktemp -d "$CODEX_HOME/skills/.pr-short.XXXXXXXX")"
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/agents" "$tmp/references" "$tmp/scripts"
cp SKILL.md "$tmp/"
cp agents/openai.yaml "$tmp/agents/"
cp references/*.md "$tmp/references/"
cp scripts/short scripts/*.py scripts/*.js scripts/*.cjs "$tmp/scripts/"
mv "$tmp" "$dst"
trap - EXIT
printf 'Installed PR Short at %s\n' "$dst"
