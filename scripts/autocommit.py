"""A repository-scoped Git hook. A queue ticket contains only an immutable commit ID."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve()
HOME = Path(os.getenv("CODEX_HOME", Path.home() / ".codex")).resolve()
STATE = HOME / "pr-short" / "auto"
MARKER = "# PR Short post-commit v1"


def git(*args):
    return sp.check_output(["git", *args], text=True).strip()


def context():
    repo = Path(git("rev-parse", "--show-toplevel")).resolve()
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    key = hashlib.sha256(os.fsencode(repo)).hexdigest()[:16]
    return repo, common / "hooks" / "post-commit", STATE / key


def owned(hook, folder):
    if not hook.is_file() or hook.is_symlink():
        return False
    return hook.read_text(errors="replace").splitlines()[1:2] == [MARKER + " " + folder.name]


def configure(repo, hook, folder, destination):
    if sp.run(["git", "config", "--get", "core.hooksPath"], stdout=sp.DEVNULL).returncode != 1:
        raise ValueError("Custom core.hooksPath. No changes made. Use manual --commit.")
    if (repo / ".git").resolve() != hook.parents[1] or not (repo / ".git").is_dir():
        raise ValueError("Enable from the primary checkout only.")
    if hook.exists() or hook.is_symlink():
        raise ValueError("Existing post-commit hook left untouched. Check auto status.")
    codex = shutil.which("codex")
    if not codex:
        raise ValueError("The Codex CLI must be installed and signed in.")
    output = (
        Path(destination).expanduser().resolve()
        if destination
        else Path.home() / "Movies" / "PR Short" / (repo.name + "-" + folder.name[:6])
    )
    if output.resolve().is_relative_to(repo):
        raise ValueError("Choose an output directory outside this repository.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    hook.parent.mkdir(parents=True, exist_ok=True)
    cfg = {"repo": str(repo), "output": str(output), "codex": codex}
    (folder / "config.json").write_text(json.dumps(cfg))
    # Pin trusted executables from installation. Never run files from a new commit.
    cmd = shlex.join([sys.executable, "-B", str(HERE), "enqueue", folder.name])
    text = (
        "#!/bin/sh\n"
        + MARKER
        + " "
        + folder.name
        + "\n"
        + "export CODEX_HOME="
        + shlex.quote(str(HOME))
        + "\n"
        + "export PATH="
        + shlex.quote(os.getenv("PATH", "/usr/bin:/bin"))
        + "\n"
        + cmd
        + " || echo 'PR Short could not queue a review. Check auto status.' >&2\nexit 0\n"
    )
    with hook.open("x") as f:
        f.write(text)
    hook.chmod(0o700)


def enqueue(repo, folder, key):
    if folder.name != key or os.getenv("PR_SHORT_RUNNING"):
        return
    oid = git("rev-parse", "--verify", "HEAD^{commit}")
    if not re.fullmatch(r"[a-f0-9]{40,64}", oid):
        raise ValueError("Invalid commit")
    state = json.loads((folder / "config.json").read_text())
    if Path(state["repo"]) != repo:
        return
    ticket = folder / (str(time.time_ns()) + "-" + oid + ".pending")
    ticket.touch(mode=0o600, exist_ok=False)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_")
        and k
        not in ("PR_SHORT_JOBS", "PR_SHORT_SETTINGS", "PYTHONPATH", "PYTHONHOME", "NODE_OPTIONS")
    }
    env["PR_SHORT_RUNNING"] = "1"
    sp.Popen(
        [sys.executable, "-B", str(HERE), "worker", key],
        cwd=folder,
        env=env,
        start_new_session=True,
        stdin=sp.DEVNULL,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        close_fds=True,
    )
    print("PR Short queued " + oid[:10], file=sys.stderr)


def worker(key):
    if not re.fullmatch("[a-f0-9]{16}", key):
        raise ValueError("Unknown job folder")
    folder = STATE / key
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # A previous interrupted worker must not spend credits by retrying silently.
        for ticket in folder.glob("*.running"):
            ticket.rename(ticket.with_suffix(".failed"))
        while (folder / "config.json").exists():
            queue = sorted(folder.glob("*.pending"))
            if not queue:
                return
            cfg = json.loads((folder / "config.json").read_text())
            ticket = queue[0]
            job = ticket.with_suffix(".running")
            try:
                ticket.rename(job)
            except FileNotFoundError:
                continue
            oid = job.stem.split("-")[-1]
            try:
                from screenplay import produce

                if not re.fullmatch(r"[a-f0-9]{40,64}", oid):
                    raise ValueError("Bad SHA")
                produce(cfg, oid)
                job.unlink()
            except Exception as exc:
                job.write_text(
                    type(exc).__name__ + ": " + getattr(exc, "stage", "generation failed")[:120]
                )
                job.rename(job.with_suffix(".failed"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enable", "disable", "status", "worker", "enqueue"])
    parser.add_argument("key", nargs="?")
    parser.add_argument("--output")
    a = parser.parse_args()
    if a.action == "worker":
        return worker(a.key)
    repo, hook, folder = context()
    config = folder / "config.json"
    if a.action == "enqueue":
        return enqueue(repo, folder, a.key)
    if a.action == "enable":
        configure(repo, hook, folder, a.output)
    if a.action == "disable":
        if owned(hook, folder):
            hook.unlink()
        config.unlink(missing_ok=True)
        for ticket in folder.glob("*.pending"):
            ticket.unlink(missing_ok=True)
    active = owned(hook, folder) and config.exists() and os.access(hook, os.X_OK)
    status = dict(
        enabled=active,
        repo=str(repo),
        output=json.loads(config.read_text())["output"] if config.exists() else None,
    )
    for state in ("pending", "running", "failed"):
        status[state] = [f.stem.split("-")[-1] for f in sorted(folder.glob("*." + state))]
    status["errors"] = {
        f.stem.split("-")[-1]: f.read_text() for f in sorted(folder.glob("*.failed"))[-5:]
    }
    print(json.dumps(status, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sp.SubprocessError) as e:
        print("PR Short:", e, file=sys.stderr)
        sys.exit(1)
