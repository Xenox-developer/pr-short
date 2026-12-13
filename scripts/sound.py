"""Per-line speech and timed foley. Local mixing with ducking during narration."""

import hashlib
import json
import math
import os
import re
import subprocess as sp
from urllib.request import build_opener, HTTPRedirectHandler, Request
import wave
import numpy as np

SR = 48000


def local_voice(cfg):
    lang = cfg["language"].lower().replace("_", "-")
    code = lang.split("-")[0]
    voices = []
    for row in sp.check_output(["say", "-v", "?"], text=True).splitlines():
        m = re.match(r"^(.*?)\s+([A-Za-z]{2,3}_[A-Za-z0-9_]+)\s+#", row)
        if not m:
            continue
        name, locale = m.groups()
        locale = locale.lower().replace("_", "-")
        if locale == lang or (code == lang and locale.split("-")[0] == code):
            voices.append(name)
    selected = cfg["tts"].get("voice")
    if selected and selected in voices:
        return selected
    if not voices or selected:
        raise ValueError(
            f"No matching local voice for {lang} ({selected or 'auto'}). Install a voice in macOS or configure an available voice. No API called."
        )
    preferences = [
        "Daniel",
        "Samantha",
        "Milena",
        "Mónica",
        "Paulina",
        "Thomas",
        "Anna",
        "Alice",
        "Kyoko",
        "Tingting",
    ]
    return next(
        (v for v in preferences if v in voices),
        next((v for v in voices if "(" not in v), voices[0]),
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def synthesize(dest, text, cfg, voice):
    if cfg["tts"]["provider"] == "local":
        sp.run(
            ["say", "-v", voice, "-r", str(cfg["tts"]["rate"]), "-o", str(dest), "-f", "-"],
            input=text.encode(),
            check=True,
            timeout=60,
        )
    else:
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise ValueError("Set OPENAI_API_KEY to use the configured OpenAI voice.")
        data = {
            "model": "gpt-4o-mini-tts",
            "input": text,
            "voice": voice,
            "response_format": "wav",
            "instructions": "Read only the supplied line exactly once in "
            + cfg["language"]
            + ". Warm cinematic narrator with restrained, playful comic timing.",
        }
        req = Request(
            "https://api.openai.com/v1/audio/speech",
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        with build_opener(NoRedirect()).open(req, timeout=90) as r:
            raw = r.read()
        if raw[:4] != b"RIFF":
            raise ValueError("Invalid speech response")
        dest.write_bytes(raw)


def speech(work, cfg):
    spec = json.loads((work / "narration.json").read_text())
    lines = spec["lines"]
    if not isinstance(lines, list) or not lines:
        raise ValueError("Missing narration")
    if spec.get("language") != cfg["language"]:
        raise ValueError("Narration language must match the job settings.")
    local = cfg["tts"]["provider"] == "local"
    voice = local_voice(cfg) if local else cfg["tts"].get("voice") or "onyx"
    items = []
    end = 0.0
    for i, line in enumerate(lines):
        text = line["text"].strip()
        if not text or len(text) > 240 or "[[" in text or "]]" in text:
            raise ValueError("Use short plain narration lines.")
        key = hashlib.sha256(json.dumps([cfg, voice, text], sort_keys=True).encode()).hexdigest()
        dest = work / (key + (".aiff" if local else ".wav"))
        if not dest.exists():
            tmp = dest.with_name("temp" + dest.suffix)
            tmp.unlink(missing_ok=True)
            synthesize(tmp, text, cfg, voice)
            tmp.replace(dest)
        raw = sp.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                dest,
                "-ac",
                "1",
                "-ar",
                str(SR),
                "-f",
                "f32le",
                "-",
            ]
        )
        y = np.frombuffer(raw, "<f4")
        idx = np.where(np.abs(y) > 0.006)[0]
        if not len(idx):
            raise ValueError("No audible speech in line " + str(i))
        y = y[max(0, idx[0] - 1800) : idx[-1] + 4400]
        peak = np.abs(y).max()
        y = np.tanh(y * 1.6 / peak) * 0.84
        start = float(line.get("at", end + float(line.get("pause", 0.35 if i else 0.45))))
        if not math.isfinite(start) or start < end - 0.00001:
            raise ValueError(f"Line {i} overlaps previous line ending at {end:.2f}s")
        end = start + len(y) / SR
        if end > 120:
            raise ValueError("Narration exceeds two minutes")
        items.append((start, end, line.get("caption", text).strip(), y))
    duration = math.ceil((end + float(spec.get("tail", 1.25))) * cfg["fps"]) / cfg["fps"]
    if not end <= duration <= 120:
        raise ValueError("Invalid tail duration")
    track = np.zeros(round(duration * SR), dtype=np.float32)
    for start, stop, cap, y in items:
        if not cap:
            raise ValueError("Missing caption")
        pos = round(start * SR)
        track[pos : pos + len(y)] = y
    np.save(work / "voice.npy", track)
    timing = dict(
        duration=duration,
        language=cfg["language"],
        voice=voice,
        cues=[dict(start=round(a, 4), end=round(b, 4), text=c) for a, b, c, _ in items],
    )
    for cue, line in zip(timing["cues"], lines):
        if "y" in line:
            if not 0.11 <= line["y"] <= 0.90:
                raise ValueError("Unsafe caption height")
            cue["y"] = line["y"]
    (work / "timing.json").write_text(json.dumps(timing, ensure_ascii=False, indent=2))
    return timing


def mix(work, events):
    # Small procedural sound palette. All cues are in absolute seconds.
    v = np.load(work / "voice.npy", allow_pickle=False)
    bus = np.zeros((len(v), 2), dtype=np.float32)
    rng = np.random.default_rng(216)
    for event in events:
        at, kind, frequency, length, gain, *rest = event
        pan = rest[0] if rest else 0
        if not (
            0 <= at < len(v) / SR
            and 20 <= frequency <= 12000
            and 0.001 <= length <= 20
            and 0 <= gain <= 1
            and -1 <= pan <= 1
        ):
            raise ValueError("Invalid foley cue " + str(event))
        a = round(at * SR)
        n = min(len(v) - a, round(length * SR))
        t = np.arange(n) / SR
        u = t / length
        p = 2 * np.pi * frequency * t
        if kind == "bell":
            y = (np.sin(p) + 0.31 * np.sin(p * 2.013) + 0.13 * np.sin(3.92 * p)) * np.exp(-5 * u)
        elif kind == "pluck":
            y = (np.sin(p) + 0.36 * np.sin(p * 2) + 0.18 * np.sin(p * 3)) * np.exp(-6 * u)
        elif kind == "pop":
            y = np.sin(p * (1.9 - 0.83 * u)) * np.exp(-6 * u)
        elif kind == "motor":
            y = (np.sin(p + 0.9 * np.sin(t * 35)) + 0.4 * np.sin(1.98 * p)) * np.sin(
                np.pi * u
            ) ** 0.5
        elif kind == "swish":
            noise = rng.standard_normal(n)
            k = max(1, min(n, int(SR / frequency)))
            y = (
                np.convolve(noise, np.ones(k) / np.sqrt(k), mode="same")
                * np.sin(np.pi * u) ** 2
                * 0.52
            )
        elif kind == "pad":
            y = (np.sin(p) + np.sin(p * 1.005)) * 0.5 * np.sin(np.pi * u)
        else:
            raise ValueError("Unknown sound " + kind)
        y *= gain * np.minimum(1, t / 0.004) * np.minimum(1, (length - t) / 0.008)
        bus[a : a + n] += y[:, None] * np.sqrt([1 - pan, 1 + pan])
    # Sidechain gain follows the voice. Normalize loudness again during MP4 encoding.
    env = np.maximum.reduceat(np.abs(v), np.arange(0, len(v), 480))
    duck = np.convolve(np.minimum(1, env * 8), np.ones(17) / 17, mode="same")
    mix = v[:, None] + bus * (1 - 0.52 * np.repeat(duck, 480)[: len(v), None])
    with wave.open(str(work / "mix.wav"), "wb") as out:
        out.setparams((2, 2, SR, 0, "NONE", ""))
        out.writeframes((np.tanh(mix * 1.20) * 31500).astype("<i2").tobytes())
