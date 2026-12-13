"""Resolve the narrator and measure the final processed speech for each caption."""

import hashlib
import json
import math
import os
import re
import shutil
import sys
import subprocess as sp
from urllib.request import build_opener, HTTPRedirectHandler, Request
import voice_models
import numpy as np

SR = 48000


def say_voice(cfg):
    if sys.platform != "darwin" or not shutil.which("say"):
        raise ValueError("No matching local voice. The say engine requires macOS.")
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


def espeak_voice(cfg):
    if not shutil.which("espeak-ng"):
        raise ValueError("No matching local voice. Install eSpeak NG and add espeak-ng to PATH.")
    lang = cfg["language"].lower()
    code = lang.split("-")[0]
    voices = []
    for row in sp.check_output(["espeak-ng", "--voices"], text=True, encoding="utf-8").splitlines():
        parts = row.split()
        if len(parts) > 1 and parts[0].isdigit() and parts[1].split("-")[0] == code:
            voices.append(parts[1])
    selected = cfg["tts"].get("voice")
    for name in [selected] if selected else [lang, code, *voices]:
        if name in voices:
            return name
    raise ValueError(f"No matching local voice for {lang}. Check espeak-ng --voices.")


def narrator(cfg):
    tts = cfg["tts"]
    provider = tts["provider"]
    selected = tts.get("voice")
    if provider == "openai":
        return provider, selected or "onyx"
    if provider not in ("local", "say", "espeak"):
        raise ValueError("Unknown voice provider")
    lang = cfg["language"].lower().split("-")[0]
    if provider == "local" and lang in voice_models.DEFAULTS:
        engine, default = voice_models.DEFAULTS[lang]
        if not selected:
            return engine, default
        if (lang == "en" and re.fullmatch(r"[ab][fm]_[a-z]+", selected)) or (
            lang == "ru" and selected in voice_models.SILERO_VOICES
        ):
            return engine, selected
        # A saved macOS voice from an earlier install is an explicit choice.
    if provider == "espeak" or (provider == "local" and sys.platform != "darwin"):
        return "espeak", espeak_voice(cfg)
    return "say", say_voice(cfg)


def check_voice(cfg):
    engine, voice = narrator(cfg)
    if engine in ("kokoro", "silero"):
        voice_models.check(engine, voice)
    return engine, voice


def local_voice(cfg):
    return narrator(cfg)[1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def synthesize(dest, text, cfg, voice):
    engine, _ = narrator(cfg)
    if engine in ("kokoro", "silero"):
        return voice_models.speech(dest, text, engine, voice, cfg["tts"]["rate"])
    if engine == "say":
        sp.run(
            ["say", "-v", voice, "-r", str(cfg["tts"]["rate"]), "-o", str(dest), "-f", "-"],
            input=text.encode(),
            check=True,
            timeout=60,
        )
    elif engine == "espeak":
        sp.run(
            [
                "espeak-ng",
                "-b",
                "1",
                "-v",
                voice,
                "-s",
                str(cfg["tts"]["rate"]),
                "-w",
                str(dest),
                "--stdin",
            ],
            input=text.encode("utf-8"),
            check=True,
            timeout=60,
        )
    elif engine == "openai":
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
    else:
        raise ValueError("Unknown speech engine")


def speech(work, cfg):
    spec = json.loads((work / "narration.json").read_text())
    lines = spec["lines"]
    if not isinstance(lines, list) or not lines:
        raise ValueError("Missing narration")
    if spec.get("language") != cfg["language"]:
        raise ValueError("Narration language must match the job settings.")
    engine, voice = narrator(cfg)
    items = []
    end = 0.0
    for i, line in enumerate(lines):
        text = line["text"].strip()
        if not text or len(text) > 240 or "[[" in text or "]]" in text:
            raise ValueError("Use short plain narration lines.")
        key = hashlib.sha256(
            json.dumps([cfg["language"], cfg["tts"], engine, voice, text], sort_keys=True).encode()
        ).hexdigest()
        dest = work / (key + (".aiff" if engine == "say" else ".wav"))
        if not dest.exists():
            tmp = dest.with_name("temp" + dest.suffix)
            tmp.unlink(missing_ok=True)
            synthesize(tmp, text, cfg, voice)
            tmp.replace(dest)
        # Kokoro and say apply rate internally. Silero uses pitch-preserving time stretching.
        speed = cfg["tts"]["rate"] / 158 if engine == "silero" else 1.0
        filters = (f"atempo={speed}," if speed != 1 else "") + (
            "highpass=f=70,acompressor=threshold=0.105:ratio=1.85:attack=16:release=135:knee=2.2:makeup=1.12,"
            "equalizer=f=6500:t=q:w=1.1:g=-1"
        )
        raw = sp.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                dest,
                "-af",
                filters,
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
        idx = np.where(np.abs(y) > 0.003)[0]
        if not len(idx):
            raise ValueError("No audible speech in line " + str(i))
        y = y[max(0, idx[0] - 1550) : idx[-1] + 3100].copy()
        window = SR // 20
        blocks = np.pad(y, (0, (-len(y)) % window)).reshape(-1, window)
        rms = np.sqrt(np.mean(blocks**2, axis=1))
        active = np.sqrt(np.mean(rms[rms > 0.085 * rms.max()] ** 2))
        if not np.isfinite(active) or active <= 0:
            raise ValueError("Invalid audio level")
        y *= min(0.124 / active, 0.91 / np.max(np.abs(y)))
        fade = min(220, len(y) // 2)
        if fade:
            ramp = np.linspace(0, 1, fade)
            y[:fade] *= ramp
            y[-fade:] *= ramp[::-1]
        start = float(line.get("at", end + float(line.get("pause", 0.35 if i else 0.45))))
        if not math.isfinite(start) or start < end - 0.00001:
            raise ValueError(f"Line {i} overlaps previous line ending at {end:.2f}s")
        end = start + len(y) / SR
        if end > 120:
            raise ValueError("Narration exceeds two minutes")
        printed = (
            re.sub(r"\+(?=[аеёиоуыэюя])", "", text, flags=re.I) if engine == "silero" else text
        )
        items.append((start, end, line.get("caption", printed).strip(), y))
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
        engine=engine,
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
