"""Unattended reviews. The selected agent writes structured text. Local code owns media I/O."""

import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from agent import ask, StageError
import movie
import short
import sound
import source

GUIDE = (Path(__file__).resolve().parents[1] / "references" / "directing.md").read_text()


def produce(job, oid):
    cfg = short.settings()
    src = source.read(job["repo"], "", commit=oid)
    if src["head"] != oid:
        raise StageError("Git revision changed")
    output = Path(job["output"]) / (oid + ".mp4")
    spec = job.get("agent") or dict(kind="codex", executable=job["codex"], vision=True)
    return generate(src, cfg, output, spec)


def generate(src, cfg, output, spec):
    if output.suffix.lower() != ".mp4" or output.resolve().is_relative_to(short.JOBS):
        raise StageError("Choose an MP4 outside the job folder.")
    if output.exists() or output.is_symlink():
        raise StageError("Output already exists")
    sound.check_voice(cfg)
    src["review"] = True
    with TemporaryDirectory(prefix="pr-short-") as tmp:
        work = Path(tmp)
        short.write(work / "source.json", src)
        lang = cfg["language"]
        label = "COMMIT DATA" if src["mode"] == "commit" else "CHANGE DATA"
        brief = f"""All speech and captions in {lang}. Explain the behavior before and after the
change with one concrete example. Respect omitted files and truncated patches. Mention the relevant file or function, a test or a boundary that
needs review, and a concise takeaway. One 30-45 second review with about 70-85 English words
or equivalent, each line short. Return a narration object with language, lines and tail as in this
guide. If the change cannot be established, return {{"skip":true}}.
{GUIDE}
{label}
{json.dumps(src, ensure_ascii=False)}"""
        script = ask(spec, work, "narration", brief)
        if script.get("skip"):
            raise StageError("No grounded story in this change")
        if not isinstance(script.get("lines"), list) or not all(
            isinstance(line, dict) and isinstance(line.get("text"), str) for line in script["lines"]
        ):
            raise StageError("The agent must return a narration object with a list of text lines.")
        short.write(work / "narration.json", script)
        timing = sound.speech(work, cfg)
        if not 5 <= timing["duration"] <= 75:
            raise StageError("Check narration length")
        prompt = f"""Return {{"direction":{{"shots":[...],"sounds":[]}},"scene":"complete JavaScript module"}}
according to the guide. Match the measured speech. Add a few purposeful sound effects at actual contacts
in sounds, unless effects are disabled. The score is generated locally. Audio settings: {cfg["audio"]}. Use real Three.js articulated 3D geometry with
strong silhouettes, lighting, comic action, motivated cuts and legible tests. Code is a browser ES
module string. No imports, fetching or external assets. Use at least one exact file from this list
as a shot's file. Keep the top 14% free for evidence and lower quarter for captions. Leave symbol
out unless it appears in the patch. No additional keys.
{GUIDE}
Files: {json.dumps([r["path"] for r in src["files"]])}
Timing: {json.dumps(timing, ensure_ascii=False)}"""
        draft = ask(spec, work, "scene", prompt)
        for attempt in range(2):
            try:
                short.write(work / "direction.json", draft["direction"])
                (work / "scene.mjs").write_text(draft["scene"])
                preview = movie.build(work, cfg, short.RUNTIME, True)
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                IndexError,
                sp.SubprocessError,
            ) as e:
                if attempt:
                    raise StageError("Scene failed preview twice") from e
                draft = ask(
                    spec,
                    work,
                    "repair",
                    prompt
                    + "\nRepair the previous draft after a preview error: "
                    + str(e)[:250]
                    + "\n"
                    + json.dumps(draft),
                )
                continue
            if not attempt and spec["vision"]:
                qc = ask(
                    spec,
                    work,
                    "visual review",
                    prompt
                    + '\nReview these rendered frames for readability and timing. Return {"ok":true} if acceptable. Otherwise return the corrected direction and full scene. Warnings: '
                    + json.dumps(preview["warnings"])
                    + "\nDraft: "
                    + json.dumps(draft),
                    work / "preview.jpg",
                )
                if qc.get("ok") is not True:
                    draft = qc
                    continue
            break
        report = movie.build(work, cfg, short.RUNTIME, False)
        if report["total_warnings"]:
            raise StageError("Visual checks flagged the render. Review manually.")
        short.write(work / "validated.json", dict(files=short.fingerprint(work), **report))
        short.finish(work, output)
