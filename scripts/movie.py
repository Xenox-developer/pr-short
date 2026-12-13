"""Build keyframes and video, preserving the original after a failed export."""

import json
import math
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from PIL import Image, ImageDraw, ImageStat
import soundtrack

HERE = Path(__file__).resolve().parent


def host(runtime, *args):
    chrome = os.environ.get("CHROME_BIN") or next(
        (
            p
            for p in [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                shutil.which("google-chrome"),
                shutil.which("chromium"),
                shutil.which("chromium-browser"),
                *[
                    str(Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe")
                    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                    if os.name == "nt" and key in os.environ
                ],
            ]
            if p and Path(p).exists()
        ),
        "",
    )
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "HOME",
            "TMPDIR",
            "LANG",
            "USER",
            "DISPLAY",
            "TMP",
            "TEMP",
            "SYSTEMROOT",
            "WINDIR",
            "LOCALAPPDATA",
            "APPDATA",
            "USERPROFILE",
            "COMSPEC",
            "PLAYWRIGHT_BROWSERS_PATH",
            "PR_SHORT_SOFTWARE_GL",
            "XDG_RUNTIME_DIR",
            "XDG_CACHE_HOME",
        )
        if k in os.environ
    }
    env.update(NODE_PATH=str(runtime / "node_modules"), CHROME_BIN=chrome)
    sp.run(
        ["node", HERE / "render.cjs", *args],
        cwd=HERE,
        env=env,
        stdin=sp.DEVNULL,
        check=True,
        timeout=2400,
    )


def sheet(path, frames, fps):
    cols = min(5, len(frames))
    board = Image.new("RGB", (cols * 225, math.ceil(len(frames) / cols) * 427), "#101824")
    draw = ImageDraw.Draw(board)
    for i, (f, file) in enumerate(frames):
        with Image.open(file) as im:
            thumb = im.convert("RGB").resize((225, 400), Image.Resampling.LANCZOS)
        x, y = (i % cols) * 225, (i // cols) * 427
        board.paste(thumb, (x, y))
        draw.text((x + 10, y + 405), f"{f / fps:05.2f}s    frame {f}", fill="white")
    board.save(path, quality=92)


def audio_filter(frames, fps):
    # FFmpeg 5 needs an explicit layout between loudnorm's resampler and apad.
    return (
        "loudnorm=I=-16:LRA=10:TP=-1.5,aresample=48000,aformat=channel_layouts=stereo,"
        f"apad,atrim=end_sample={round(frames * 48000 / fps)},asetpts=N/SR/TB"
    )


def validation(path, cfg, frames):
    data = json.loads(
        sp.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", path])
    )
    streams = {s["codec_type"]: s for s in data["streams"]}
    v = streams["video"]
    a = streams["audio"]
    if (
        v["codec_name"],
        int(v["width"]),
        int(v["height"]),
        int(v["nb_frames"]),
        a["codec_name"],
        int(a["sample_rate"]),
        int(a["channels"]),
    ) != ("h264", cfg["width"], cfg["height"], frames, "aac", 48000, 2):
        raise ValueError("Unexpected output streams")
    if max(abs(float(s["duration"]) - frames / cfg["fps"]) for s in (v, a)) > 0.025:
        raise ValueError("Audio/video timing mismatch")
    proc = sp.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-xerror",
            "-i",
            path,
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    import re

    level = re.search(r"mean_volume: ([-\d.]+) dB", proc.stderr)
    if not level or float(level[1]) < -43:
        raise ValueError("No audible narration in MP4")
    return dict(
        seconds=frames / cfg["fps"],
        frames=frames,
        audio_db=float(level[1]),
        bytes=path.stat().st_size,
    )


def evidence(source, shots):
    """Derive the visible reference from the actual diff, not from generated text."""
    result = []
    files = {f["path"]: f["patch"] for f in source["files"]}
    mode = source["mode"]
    tag = (
        "#" + str(source["number"])
        if mode == "pr"
        else source["head"][:8]
        if mode == "commit"
        else mode
    )
    for shot in shots:
        name = shot.get("file")
        if not name:
            continue
        if name not in files:
            raise ValueError(f"Unknown evidence path: {name}")
        symbol = shot.get("symbol", "")
        if symbol and (len(symbol) > 34 or symbol not in files[name] or "\n" in symbol):
            raise ValueError(f"Symbol missing from patch for {name}: {symbol}")
        result.append(dict(at=shot["at"], tag=tag, file=name, symbol=symbol))
    if (mode == "commit" or source.get("review")) and not result:
        raise ValueError("A review needs a shot with a real file path from source.json")
    return result


def build(work, cfg, runtime, preview):
    timeline = json.loads((work / "timing.json").read_text())
    direction = json.loads((work / "direction.json").read_text())
    shots = direction["shots"]
    source = json.loads((work / "source.json").read_text())
    timeline["evidence"] = evidence(source, shots)
    options = cfg.get("audio", dict(music=True, effects=True))
    seed = int(source.get("digest", "0")[:8], 16)
    fps = cfg["fps"]
    total = round(timeline["duration"] * fps)
    width, height = (450, 800) if preview else (cfg["width"], cfg["height"])
    starts = [math.ceil(x["at"] * fps - 1e-8) for x in shots]
    if not starts or starts[0] != 0 or starts != sorted(set(starts)) or starts[-1] >= total:
        raise ValueError("Shots need increasing start times from zero")
    checks = {}
    focus = {}
    review = set()
    for shot, lo, hi in zip(shots, starts, starts[1:] + [total]):
        if not all(shot.get(k) for k in ["purpose", "camera", "action"]):
            raise ValueError("Incomplete shot direction")
        at = math.ceil(shot["beat"] * fps - 1e-8)
        if not lo <= at < hi:
            raise ValueError("Beat outside its shot " + str(shot["beat"]))
        review.update([lo, at, hi - 1])
        ids = shot.get("focus", [])
        if ids:
            checks[at] = dict(parts=ids, anchors=[])
            focus[at] = ids
    events = soundtrack.cues(direction, timeline["duration"]) if options["effects"] else []
    if not preview:
        (work / "validated.json").unlink(missing_ok=True)
    request = dict(timing=timeline, checks=checks, frames=sorted(review) if preview else None)
    (work / "job.json").write_text(json.dumps(request))
    target = work / ("preview.jpg" if preview else "review.jpg")
    with TemporaryDirectory(dir=work) as folder:
        tmp = Path(folder)
        host(
            runtime,
            work / "scene.mjs",
            tmp,
            str(width),
            str(height),
            str(fps),
            str(total),
            tmp / "trace.json",
            "render",
            work / "job.json",
        )

        def frame(f):
            return tmp / f"{f:08}.jpg"

        sheet(target, [(f, frame(f)) for f in sorted(review)], fps)
        samples = json.loads((tmp / "trace.json").read_text())
        warnings = []
        if len(set(s["pixels"] for s in samples)) < 2:
            raise ValueError("Static film")
        for s in samples:
            f = s["frame"]
            for name in focus.get(f, []):
                seen, all_pixels = s.get("areas", {}).get(name, [0, 0])
                if seen < width * height * 0.0004 or seen < all_pixels * 0.15:
                    warnings.append(
                        f"{name} may be obscured at {f / fps:.2f}s ({seen}/{all_pixels}px)"
                    )
            if f in review:
                with Image.open(frame(f)) as im:
                    if max(ImageStat.Stat(im.crop((0, 0, width, int(height * 0.70)))).stddev) < 3:
                        warnings.append(f"Nearly uniform frame at {f / fps:.2f}s")
        if not preview:
            for a, b in zip(samples, samples[1:]):
                if b["frame"] in starts:
                    continue
                x, y = a["pose"], b["pose"]
                if (
                    math.dist(x[:3], y[:3]) > 0.18 * max(0.5, x[-1])
                    or abs(sum(i * j for i, j in zip(x[3:7], y[3:7]))) < 0.985
                ):
                    warnings.append(f"Check camera jump at {b['frame'] / fps:.2f}s")
            soundtrack.mix(work, shots, events, options, seed)
            candidate = work / "candidate.mp4"
            sp.run(
                [
                    "ffmpeg",
                    "-y",
                    "-nostdin",
                    "-v",
                    "error",
                    "-xerror",
                    "-framerate",
                    str(fps),
                    "-i",
                    tmp / "%08d.jpg",
                    "-i",
                    work / "mix.wav",
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "16",
                    "-vf",
                    "scale=iw:ih:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p,setsar=1",
                    "-color_primaries",
                    "bt709",
                    "-colorspace",
                    "bt709",
                    "-color_trc",
                    "bt709",
                    "-af",
                    audio_filter(total, fps),
                    "-ar",
                    "48000",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-movie_timescale",
                    "48000",
                    "-movflags",
                    "+faststart",
                    candidate,
                ],
                check=True,
                timeout=1200,
            )
            report = validation(candidate, cfg, total)
        else:
            report = {}
    report.update(sheet=str(target), warnings=warnings[:16], total_warnings=len(warnings))
    return report
