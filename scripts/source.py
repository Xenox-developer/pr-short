"""Collect evidence only. Never check out a PR, stage, run builds or change refs."""

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
from urllib.parse import urlparse

SKIP = re.compile(
    r"(?i)(?:^|/)(?:\.git|\.env[^/]*|\.npmrc|\.pypirc|\.netrc|\.ssh|\.aws|\.venv|\.cache|node_modules|\.next|__pycache__|dist|build|target|coverage|\.runs|\.local|vendor|\.gradle|DerivedData|out|output|outputs|id_rsa|id_ed25519|[^/]*(?:credentials|password|secret|private[-_]?key|token\.json)[^/]*)(?:/|$)|(?:\.min\.[cm]?js|\.map|\.lock|lock\.json|\.pem|\.key|\.p12|\.pfx|\.der|\.jks|\.kdbx|\.sqlite3?|\.db|\.bin|\.png|\.mp[34]|\.web[mp]|\.gif|\.wav|\.mov|\.jpe?g|\.glb|\.ttf|\.pdf|\.zip|\.gz|\.pyc|\.dylib|\.exe|\.wasm|\.so)$"
)
SENSITIVE = re.compile(
    r"(?i)(?:\b(?:api[_-]?key|auth(?:orization)?|access[_-]?token|password|passwd|secret|token)\b[\x22\x27]?\s*[:=]|(?:gh[pousr]_|github_pat_|sk-|AKIA|xox[bp]-)[A-Za-z0-9_-]{10,}|://\S+:\S+@|BEGIN .*PRIVATE KEY|[a-z0-9+/=_-]{60,})"
)


def clean(text):
    text = re.sub(
        r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
        "[omitted]",
        text,
        flags=re.S,
    )
    return "\n".join(
        "[omitted]" if SENSITIVE.search(line) else line[:700] for line in text.splitlines()
    )


def names_for_header(first):
    """Git quotes paths with control bytes or non-ASCII, sometimes only one side."""
    if '"' not in first:
        a, sep, b = first.partition(" b/")
        return (a[2:], b) if sep and a.startswith("a/") else None
    match = re.fullmatch(r'("(?:[^"\\]|\\.)*"|a/.*?) ("(?:[^"\\]|\\.)*"|b/.*)', first)
    if not match:
        return None

    def unpack(x):
        if not x.startswith('"'):
            return x
        data = ast.literal_eval("b" + x)
        return data.decode("utf-8", "replace")

    try:
        a, b = map(unpack, match.groups())
        return (a[2:], b[2:]) if a.startswith("a/") and b.startswith("b/") else None
    except (ValueError, SyntaxError):
        return None


def read(repo, target, base=None, *, commit=None, patch_file=None):
    repo = Path(repo).resolve()
    env = dict(
        os.environ,
        GIT_OPTIONAL_LOCKS="0",
        GIT_LITERAL_PATHSPECS="1",
        GIT_TERMINAL_PROMPT="0",
        GH_PROMPT_DISABLED="1",
        GH_NO_UPDATE_NOTIFIER="1",
        GH_PAGER="cat",
        NO_COLOR="1",
    )

    def call(*args, optional=False, raw=False):
        if args[0] == "git":
            args = ("git", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", *args[1:])
        res = sp.run(args, cwd=repo, env=env, capture_output=True, timeout=80, stdin=sp.DEVNULL)
        if res.returncode:
            if optional:
                return ""
            raise ValueError(
                f"{args[0]} failed: " + clean(res.stderr.decode(errors="replace"))[:480]
            )
        return res.stdout if raw else res.stdout.decode("utf-8", "replace").rstrip("\n")

    files = []
    skipped = 0

    def add(name, patch):
        nonlocal skipped
        if (
            not name
            or SKIP.search(name)
            or SENSITIVE.search(name)
            or "\0" in patch
            or re.search(r"(?m)^(?:Binary files .+ differ|GIT binary patch)$", patch)
            or not patch.strip()
        ):
            skipped += 1
            return
        files.append((name, clean(patch)))

    def add_diff(patch):
        nonlocal skipped
        for chunk in re.split(r"(?m)^diff --git ", patch)[1:]:
            first = chunk.split("\n", 1)[0]
            paths = names_for_header(first)
            if not paths or SKIP.search(paths[0]) or SENSITIVE.search(paths[0]):
                skipped += 1
                continue
            add(paths[1], "diff --git " + chunk)

    if patch_file is not None:
        if commit is not None or target or base:
            raise ValueError("Choose just one source")
        path = Path(patch_file).expanduser()
        if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Supply a Git patch up to 16 MiB")
        add_diff(path.read_text(encoding="utf-8", errors="replace"))
        meta = dict(mode="patch", head=None, base=None)
    elif commit is not None:
        if target or base or not commit:
            raise ValueError("Select exactly one commit or another change source.")
        github = re.fullmatch(
            r"(?:https://github\.com/([\w.-]+/[\w.-]+)/commit/|([\w.-]+/[\w.-]+)@)([a-fA-F0-9]{7,40})/?(?:[?#].*)?",
            commit,
        )
        if github:
            slug = github[1] or github[2]
            if any(part in (".", "..") for part in slug.split("/")):
                raise ValueError("Invalid repository name")
            oid = github[3].lower()
            pages = json.loads(
                call(
                    "gh", "api", "--paginate", "--slurp", f"repos/{slug}/commits/{oid}?per_page=100"
                )
            )
            info = pages[0]
            head = info["sha"]
            if not head.startswith(oid) or any(row["sha"] != head for row in pages):
                raise ValueError("Commit identity changed while reading GitHub")
            parents = [row["sha"] for row in info["parents"]]
            message = info["commit"]["message"]
            meta = {"url": f"https://github.com/{slug}/commit/{head}"}
            count = 0
            for page in pages:
                for file in page.get("files", []):
                    count += 1
                    if SKIP.search(file.get("previous_filename", "")) or not file.get("patch"):
                        skipped += 1
                        continue
                    add(file["filename"], file["patch"])
            if count >= 3000:
                raise ValueError("Large commit. Select the local commit for a complete comparison.")
        else:
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._/^~-]*", commit) or ".." in commit:
                raise ValueError("Use a local revision, GitHub commit URL, or owner/repo@SHA")
            head = call("git", "rev-parse", "--verify", "--end-of-options", commit + "^{commit}")
            header = call("git", "cat-file", "commit", head).split("\n\n", 1)[0]
            parents = re.findall(r"^parent ([a-f0-9]{40,64})$", header, re.M)
            message = call("git", "show", "--no-patch", "--format=%B", head)
            before = parents[0] if parents else call("git", "hash-object", "-t", "tree", "--stdin")
            patch = call(
                "git",
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--no-color",
                "--no-renames",
                "-U3",
                before,
                head,
                "--",
            )
            add_diff(patch)
            meta = {}
        title, _, body = clean(message).partition("\n")
        meta.update(
            mode="commit",
            head=head,
            base=parents[0] if parents else None,
            parents=parents,
            title=title,
            body=body.strip()[:5000],
        )
    elif target in ("--local", "--branch"):
        repo = Path(call("git", "rev-parse", "--show-toplevel"))
        head = call("git", "rev-parse", "--verify", "HEAD", optional=True)
        if call("git", "ls-files", "-u"):
            raise ValueError("Resolve the merge conflict or select a PR first.")
        start = head
        if target == "--branch":
            if not head:
                raise ValueError("No commits. Use --local.")
            if not base:
                base = call(
                    "git",
                    "symbolic-ref",
                    "-q",
                    "--short",
                    "refs/remotes/origin/HEAD",
                    optional=True,
                )
            if not base:
                names = {
                    n
                    for n in call(
                        "git",
                        "for-each-ref",
                        "--format=%(refname:short)",
                        "refs/heads",
                        "refs/remotes/origin",
                    ).splitlines()
                    if n in ("main", "master", "origin/main", "origin/master")
                }
                choices = {n.split("/")[-1] for n in names}
                if len(choices) != 1:
                    raise ValueError("Specify --base REF to identify the main branch.")
                base = choices.pop()
                if "origin/" + base in names:
                    base = "origin/" + base
            if not base or base.startswith("-"):
                raise ValueError("Invalid base ref")
            rev = call("git", "rev-parse", "--verify", "--end-of-options", base + "^{commit}")
            start = call("git", "merge-base", rev, head)
        if not start:
            start = call("git", "hash-object", "-t", "tree", "--stdin")
        meta = dict(mode=target[2:], head=head, base=start, ref=base)
        diff = ["git", "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames"]
        tracked = call(*diff, "--name-only", "-z", start, "--", raw=True).split(b"\0")
        others = call("git", "ls-files", "--others", "--exclude-standard", "-z", raw=True).split(
            b"\0"
        )
        new_names = set(others)
        for raw in dict.fromkeys(tracked + others):
            if not raw:
                continue
            name = os.fsdecode(raw)
            if not name.isprintable():
                skipped += 1
                continue
            path = repo / name
            if (
                SKIP.search(name)
                or SENSITIVE.search(name)
                or path.is_symlink()
                or not path.resolve().is_relative_to(repo)
                or (path.exists() and (not path.is_file() or path.stat().st_size > 1500000))
            ):
                skipped += 1
                continue
            if raw not in new_names:
                add(name, call(*diff, "-U3", start, "--", name))
            else:
                data = path.read_bytes()
                if b"\0" in data:
                    skipped += 1
                    continue
                add(
                    name,
                    "\n".join("+" + line for line in data.decode("utf-8", "replace").splitlines()),
                )
    else:
        if base:
            raise ValueError("--base is for --branch.")
        if target and not re.fullmatch(
            r"(?:[1-9]\d*|https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9]\d*/?)", target
        ):
            raise ValueError("Expected GitHub PR URL, number, --local or --branch.")
        view = ["gh", "pr", "view", *([target.rstrip("/")] if target else []), "--json"]
        keys = "number,url,title,body,baseRefOid,headRefOid"
        info = json.loads(call(*view, keys))
        url = info["url"]
        if urlparse(url).hostname != "github.com":
            raise ValueError("Unexpected PR host")
        patch = call("gh", "pr", "diff", url, "--color", "never")
        snapshot = json.loads(call("gh", "pr", "view", url, "--json", "baseRefOid,headRefOid"))
        if any(snapshot[k] != info[k] for k in snapshot):
            raise ValueError("PR changed while reading. Retry.")
        meta = dict(
            mode="pr",
            url=url,
            number=info["number"],
            title=clean(info["title"]),
            body=clean(info["body"] or "")[:5000],
            head=info["headRefOid"],
            base=info["baseRefOid"],
        )
        add_diff(patch)
    if not files:
        raise ValueError("No usable changes in this source. Nothing to render.")
    limit = 100000
    chosen = []
    for name, patch in sorted(files, key=lambda pair: len(pair[1])):
        n = min(len(patch), limit, 22000)
        if n <= 0:
            break
        chosen.append(dict(path=name, patch=patch[:n], truncated=n < len(patch)))
        limit -= n
    return dict(
        **meta,
        files=chosen,
        omitted=skipped + len(files) - len(chosen),
        partial=len(files) > len(chosen) or any(row["truncated"] for row in chosen),
        digest=hashlib.sha256(json.dumps(files, ensure_ascii=True).encode()).hexdigest(),
    )
