"""Shared runtime location for installed skills, standalone commands and Git workers."""

import os
from pathlib import Path


def state_root():
    if os.getenv("PR_SHORT_HOME"):
        return Path(os.environ["PR_SHORT_HOME"]).expanduser().resolve()
    legacy = Path(os.getenv("CODEX_HOME", Path.home() / ".codex")).expanduser() / "pr-short"
    portable = Path.home() / ".pr-short"
    if legacy.is_dir() or (os.getenv("CODEX_HOME") and not portable.is_dir()):
        return legacy.resolve()
    return portable.resolve()


ROOT = state_root()
PYTHON = ROOT / "python" / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
