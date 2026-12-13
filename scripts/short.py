#!/usr/bin/env python3
"""PR Short. Turn a change into a narrated Three.js cartoon."""

import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import uuid

import agent
import movie
import sound
import source
import voice_models

from paths import ROOT

RUNTIME = ROOT / "runtime"
CONFIG = Path(os.environ.get("PR_SHORT_SETTINGS", ROOT / "settings.json")).resolve()
JOBS = Path(os.getenv("PR_SHORT_JOBS", Path(tempfile.gettempdir()) / "pr-short-jobs")).resolve()
DEFAULTS = dict(
    language="en",
    audio=dict(music=True, effects=True),
    tts=dict(provider="local", voice=None, rate=158),
    width=1080,
    height=1920,
    fps=30,
)


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def read(p):
    return json.loads(p.read_text())


def write(p, x):
    tmp = p.with_name("." + p.name + "." + uuid.uuid4().hex)
    tmp.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(p)


def settings():
    cfg = read(CONFIG) if CONFIG.exists() else json.loads(json.dumps(DEFAULTS))
    if not re.fullmatch("[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*", cfg["language"]):
        raise ValueError("Use a language tag such as en or pt-BR.")
    # Older settings predate music and effects. Leave explicit choices intact.
    audio = cfg.setdefault("audio", {})
    if not isinstance(audio, dict):
        raise ValueError("Invalid audio settings")
    for key, default in DEFAULTS["audio"].items():
        if not isinstance(audio.setdefault(key, default), bool):
            raise ValueError(f"{key} must be a boolean")
    if cfg["tts"]["provider"] not in ("local", "say", "espeak", "openai"):
        raise ValueError("Unknown voice provider")
    if not 95 <= cfg["tts"]["rate"] <= 250:
        raise ValueError("Invalid speech rate")
    if [cfg[k] for k in ("width", "height", "fps")] != [1080, 1920, 30]:
        raise ValueError("Expected 1080x1920, 30 fps")
    return cfg


def config(args, cfg):
    if args.language:
        if not re.fullmatch("[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*", args.language):
            raise ValueError("Use a language tag")
        if cfg["language"] != args.language:
            cfg["tts"]["voice"] = None
        cfg["language"] = args.language
    if args.provider and args.provider != cfg["tts"]["provider"]:
        cfg["tts"].update(provider=args.provider, voice=None)
    if args.voice:
        cfg["tts"]["voice"] = None if args.voice == "auto" else args.voice
    if args.rate is not None:
        if not 95 <= args.rate <= 250:
            raise ValueError("Expected 95–250 words/minute")
        cfg["tts"]["rate"] = args.rate
    for key in ("music", "effects"):
        if getattr(args, key) is not None:
            cfg["audio"][key] = getattr(args, key) == "on"
    if any(
        getattr(args, name) is not None
        for name in ("language", "provider", "voice", "rate", "music", "effects")
    ):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        write(CONFIG, cfg)
    emit(dict(settings=str(CONFIG), **cfg))


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fingerprint(work):
    return {
        f: digest(work / f)
        for f in (
            "scene.mjs",
            "narration.json",
            "direction.json",
            "timing.json",
            "voice.npy",
            "candidate.mp4",
        )
    }


def finish(work, out):
    info = read(work / "validated.json")
    if info["files"] != fingerprint(work):
        raise ValueError("Render changed. Review a new render first.")
    out = Path(out).expanduser().resolve()
    if out.suffix.lower() != ".mp4" or out.is_relative_to(JOBS):
        raise ValueError("Choose an MP4 outside the job folder.")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent / (".pr-short-" + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("xb") as dest, (work / "candidate.mp4").open("rb") as src:
            shutil.copyfileobj(src, dest)
        if digest(tmp) != info["files"]["candidate.mp4"]:
            raise ValueError("Copy failed")
        try:
            os.link(tmp, out)  # Atomic, never replace an earlier export.
        except OSError as exc:
            if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.ENOSYS, errno.EXDEV) and getattr(
                exc, "winerror", None
            ) not in (1, 50):
                raise
            # exFAT and some network shares cannot create hard links.
            with out.open("xb") as dest:
                try:
                    with tmp.open("rb") as src:
                        shutil.copyfileobj(src, dest)
                    dest.flush()
                except BaseException:
                    dest.close()
                    out.unlink(missing_ok=True)
                    raise
    finally:
        tmp.unlink(missing_ok=True)
    if digest(out) != info["files"]["candidate.mp4"]:
        raise ValueError("Export verification failed")
    shutil.rmtree(work)
    emit(dict(path=str(out), **{k: info[k] for k in ("seconds", "frames", "bytes", "audio_db")}))


def main():
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("doctor")
    subs.add_parser("models", help="Install or verify the pinned local speech models")
    c = subs.add_parser("config")
    c.add_argument("--language")
    c.add_argument("--provider", choices=["local", "say", "espeak", "openai"])
    c.add_argument("--music", choices=["on", "off"])
    c.add_argument("--effects", choices=["on", "off"])
    c.add_argument("--voice")
    c.add_argument("--rate", type=int)
    for name in ("begin", "run"):
        start = subs.add_parser(name)
        if name == "run":
            agent.options(start)
            start.add_argument("--output", required=True, type=Path)
            start.add_argument("--language", help="Override the language for this run only")
        start.add_argument("pr", nargs="?", default="")
        start.add_argument("--repo", default=".")
        m = start.add_mutually_exclusive_group()
        m.add_argument("--branch", action="store_true")
        m.add_argument("--local", action="store_true")
        m.add_argument("--patch", type=Path, help="Read a saved git diff without a checkout")
        m.add_argument("--commit", nargs="?", const="HEAD", metavar="REVISION")
        start.add_argument("--base")
        start.add_argument("--review", action="store_true")
    for cmd in ["voice", "preview", "render", "finish", "discard"]:
        sub = subs.add_parser(cmd)
        sub.add_argument("job", type=Path)
        if cmd == "finish":
            sub.add_argument("output")
    args = parser.parse_args()
    command = args.command
    if command == "models":
        voice_models.install()
        return emit(dict(models=str(voice_models.MODEL_DIR), verified=list(voice_models.FILES)))
    cfg = settings()
    if command == "config":
        return config(args, cfg)
    if command == "doctor":
        for name in ("ffmpeg", "ffprobe", "node", "git"):
            if not shutil.which(name):
                raise ValueError("Missing " + name)
        movie.host(RUNTIME, "--check")
        if cfg["tts"]["provider"] == "openai" and not os.getenv("OPENAI_API_KEY"):
            raise ValueError("OPENAI_API_KEY unavailable. Set it or select local speech.")
        engine, voice = sound.check_voice(cfg)
        return emit(
            dict(engine=engine, voice=voice, github=bool(shutil.which("gh")), webgl=True, **cfg)
        )
    if command in ("begin", "run"):
        if (args.pr and (args.local or args.branch or args.patch or args.commit is not None)) or (
            args.base and not args.branch
        ):
            parser.error("Choose one source. --base requires --branch.")
        if args.pr and (
            "/commit/" in args.pr
            or "@" in args.pr
            or (re.fullmatch("[0-9a-fA-F]{7,64}", args.pr) and not args.pr.isdecimal())
        ):
            args.commit, args.pr = args.pr, ""
        if command == "run":
            spec = agent.select(args)
            if args.language and args.language != cfg["language"]:
                if not re.fullmatch("[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*", args.language):
                    raise ValueError("Use a language tag")
                cfg.update(language=args.language)
                cfg["tts"]["voice"] = None
        src = source.read(
            args.repo,
            "--local" if args.local else "--branch" if args.branch else args.pr,
            args.base,
            commit=args.commit,
            patch_file=args.patch,
        )
        src["review"] = args.review or src["mode"] == "commit"
        if command == "run":
            from screenplay import generate

            return generate(src, cfg, args.output.expanduser().absolute(), spec)
        JOBS.mkdir(parents=True, exist_ok=True, mode=0o700)
        work = JOBS / uuid.uuid4().hex
        work.mkdir(mode=0o700)
        write(work / "source.json", src)
        write(work / "job-settings.json", cfg)
        return emit(
            dict(
                job=str(work),
                language=cfg["language"],
                provider=cfg["tts"]["provider"],
                source={k: v for k, v in src.items() if k not in ("files", "body", "partial")},
                files=len(src["files"]),
                partial=src["partial"],
            )
        )
    work = args.job.absolute()
    if (
        work.is_symlink()
        or work.resolve().parent != JOBS
        or not re.fullmatch("[a-f0-9]{32}", work.name)
        or not (work / "job-settings.json").is_file()
    ):
        raise ValueError("Expected the directory returned by begin.")
    if command == "discard":
        return shutil.rmtree(work)
    if command == "finish":
        return finish(work, args.output)
    saved = read(work / "job-settings.json")
    if cfg != saved:
        if command != "voice":
            raise ValueError("Settings changed. Update narration and run voice again.")
        write(work / "job-settings.json", cfg)
    if command == "voice":
        (work / "voice-hash.json").unlink(missing_ok=True)
        (work / "validated.json").unlink(missing_ok=True)
        timing = sound.speech(work, cfg)
        write(
            work / "voice-hash.json",
            {
                f: digest(work / f)
                for f in ("narration.json", "timing.json", "voice.npy", "job-settings.json")
            },
        )
        return emit(timing)
    if any(digest(work / f) != value for f, value in read(work / "voice-hash.json").items()):
        raise ValueError("Re-run voice after editing narration.")
    report = movie.build(work, cfg, RUNTIME, command == "preview")
    if command == "render":
        write(work / "validated.json", dict(files=fingerprint(work), **report))
    emit(report)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sp.SubprocessError) as e:
        print("PR Short:", e, file=sys.stderr)
        sys.exit(1)
