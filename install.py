#!/usr/bin/env python3
"""Bootstrap a shared runtime and optionally register PR Short with a local agent."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "scripts"))
from paths import ROOT, PYTHON  # noqa: E402


def target_dir(target, custom):
    if custom:
        return Path(custom).expanduser().resolve() / "pr-short"
    if target == "runtime":
        return None
    home = Path.home()
    base = (
        Path(os.getenv("CODEX_HOME", home / ".codex"))
        if target == "codex"
        else home / ("." + target)
    )
    return base.expanduser().resolve() / "skills" / "pr-short"


def register(dest):
    if dest is None:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "pr-short"
        for pattern in (
            "SKILL.md",
            "agents/*.yaml",
            "references/*.md",
            "scripts/short",
            "scripts/*.py",
            "scripts/*.js",
            "scripts/*.cjs",
        ):
            for src in BASE.glob(pattern):
                dst = stage / src.relative_to(BASE)
                dst.parent.mkdir(exist_ok=True, parents=True)
                shutil.copy2(src, dst)
        if dest.exists() or dest.is_symlink():
            raise ValueError(f"Existing directory left untouched at {dest}")
        stage.rename(dest)
    print("Installed skill at", dest)


def setup(args):
    if sys.version_info < (3, 11):
        raise ValueError("Use Python 3.11 or newer (3.12 recommended)")
    for tool in ("git", "node", "npm", "ffmpeg", "ffprobe", "curl"):
        if not shutil.which(tool):
            raise ValueError("Missing " + tool)
    sp.run(
        [
            "node",
            "-e",
            'if (+process.versions.node.split(".")[0]<20) throw Error("Node 20+ required")',
        ],
        check=True,
    )
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not PYTHON.is_file():
        sp.run([sys.executable, "-m", "venv", ROOT / "python"], check=True)
    pip = [PYTHON, "-m", "pip", "install", "--disable-pip-version-check"]
    if sys.platform == "linux":
        sp.run(
            [*pip, "--index-url", "https://download.pytorch.org/whl/cpu", "torch>=2.7.1,<3"],
            check=True,
        )
    sp.run([*pip, "-r", BASE / "requirements.txt"], check=True)
    runtime = ROOT / "runtime"
    runtime.mkdir(exist_ok=True)
    sp.run(
        [
            shutil.which("npm"),
            "install",
            "--prefix",
            ".",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--save-exact",
            "three@0.187.0",
            "playwright@1.62.1",
        ],
        cwd=runtime,
        check=True,
    )
    if args.chromium:
        sp.run(
            ["node", runtime / "node_modules/playwright/cli.js", "install", "chromium"], check=True
        )
    cli = [PYTHON, "-B", "-X", "utf8", BASE / "scripts/short.py"]
    sp.run([*cli, "models"], check=True)
    sp.run([*cli, "doctor"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--target", choices=["agents", "claude", "gemini", "codex", "runtime"], default="agents"
    )
    group.add_argument("--skills-dir", help="Custom parent of the pr-short skill directory")
    parser.add_argument("--chromium", action="store_true", help="Also download Playwright Chromium")
    parser.add_argument(
        "--register-only", action="store_true", help="Reuse a working runtime without downloads"
    )
    args = parser.parse_args()
    dest = target_dir(args.target, args.skills_dir)
    if dest and (dest.exists() or dest.is_symlink()):
        raise ValueError(
            f"Existing installation at {dest}. Use --target runtime to refresh dependencies."
        )
    print("Runtime at", ROOT, flush=True)
    if args.register_only:
        sp.run([sys.executable, "-B", BASE / "scripts/pr_short.py", "doctor"], check=True)
    else:
        setup(args)
    register(dest)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sp.SubprocessError) as exc:
        sys.exit(f"Installation failed. {exc}")
