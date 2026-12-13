#!/usr/bin/env python3
"""Dependency-free launcher for CLI tools and Agent Skills hosts."""

from pathlib import Path
from importlib.util import find_spec
import subprocess
import sys
from paths import PYTHON

if __name__ == "__main__":
    args = sys.argv[1:]
    auto = args[:1] == ["auto"]
    entry = Path(__file__).with_name("autocommit.py" if auto else "short.py")
    py = PYTHON if PYTHON.is_file() else sys.executable
    if not PYTHON.is_file() and any(
        find_spec(package) is None for package in ("filelock", "numpy", "PIL", "scipy")
    ):
        sys.exit(
            "PR Short dependencies missing. From the PR Short checkout, run "
            "python install.py --target runtime or set PR_SHORT_HOME to your installed runtime."
        )
    result = subprocess.run([py, "-X", "utf8", "-B", entry, *args[int(auto) :]])
    sys.exit(result.returncode)
