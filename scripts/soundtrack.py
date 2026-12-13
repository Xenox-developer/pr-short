"""Procedural stereo score and synchronised foley for arbitrary shot durations."""

import math
import wave
import numpy as np
from scipy import signal
from sound import SR

# frequency, duration, gain, pan. A two-item cue uses the preset.
PRESETS = {
    "paper": (430, 0.24, 0.10, -0.3),
    "projector": (88, 1.35, 0.043, 0.43),
    "click": (286, 0.082, 0.135, 0.26),
    "impact": (184, 0.145, 0.116, 0),
    "applause": (920, 1.62, 0.014, 0),
    "jump": (382, 0.26, 0.043, -0.19),
    "chime": (784, 0.96, 0.05, 0.22),
    "pop": (292, 0.22, 0.094, 0),
    "pluck": (392, 0.45, 0.05, -0.28),
    "bell": (660, 0.72, 0.047, 0.21),
    "motor": (110, 0.65, 0.046, 0),
    "swish": (1810, 0.22, 0.057, 0.18),
    "pad": (220, 1.6, 0.029, 0),
}


def cues(direction, seconds):
    events = direction.get("sounds") or []
    if not events:
        # Light punctuation at actual action beats, even for an older, silent scene plan.
        beats = [s["beat"] for s in direction["shots"]]
        last = -2.0
        for i, at in enumerate(beats):
            if at - last >= 1.55 or i == len(beats) - 1:
                kind = "chime" if i == len(beats) - 1 else ("swish", "pluck", "pop")[i % 3]
                events.append([at, kind])
                last = at
    result = []
    for row in events:
        if not isinstance(row, (tuple, list)) or len(row) not in (2, 5, 6):
            raise ValueError("Use [time, sound] or [time, sound, Hz, seconds, gain, optional pan]")
        at, kind, *spec = row
        if not isinstance(kind, str) or kind not in PRESETS:
            raise ValueError(f"Unknown sound {kind}")
        if not spec:
            spec = PRESETS[kind]
        f, d, g, *rest = spec
        p = rest[0] if rest else 0
        if not all(type(v) in (float, int) and math.isfinite(v) for v in (at, f, d, g, p)) or not (
            0 <= at < seconds
            and 20 <= f <= 12000
            and 0.001 <= d <= 20
            and 0 <= g <= 1
            and -1 <= p <= 1
        ):
            raise ValueError("Invalid foley cue " + str(row))
        result.append((at, kind, f, d, g, p))
    return result


def fade(x, seconds):
    n = min(round(seconds * SR), len(x))
    if n:
        x[-n:] *= np.linspace(1, 0, n, dtype=np.float32)


def send(bus, start, wav, gain, pan):
    first = round(start * SR)
    n = min(len(wav), len(bus) - first)
    if n <= 0:
        return
    x = wav[:n].copy()
    fade(x, min(0.014, n / SR * 0.18))
    bus[first : first + n, 0] += gain * math.sqrt(1 - pan) * x
    bus[first : first + n, 1] += gain * math.sqrt(1 + pan) * x


def tone(t, freq):
    return np.sin(2 * np.pi * freq * t)


def envelope(t, rise, fall):
    return (1 - np.exp(-t / rise)) * np.exp(-t / fall)


def noise(rng, t, lo, hi):
    y = signal.sosfilt(
        signal.butter(2, [lo, hi], fs=SR, btype="bandpass", output="sos"),
        rng.standard_normal(len(t)),
    )
    return y / max(1e-6, y.std())


def effect(rng, kind, f, d):
    t = np.arange(round(SR * d)) / SR
    u = t / d
    if kind in {"click", "impact", "paper"}:
        hit = t if kind != "paper" else np.maximum(0, t - d * 0.66)
        wood = tone(hit, f) + 0.67 * tone(hit, 1.63 * f) + 0.51 * noise(rng, t, 640, 2680)
        tap = wood * envelope(hit, 0.0007, 0.014) + 0.46 * noise(rng, t, 4200, 10000) * envelope(
            hit, 0.0006, 0.0023
        )
        if kind == "paper":
            tap += (
                0.53
                * noise(rng, t, 530, 5300)
                * np.sin(np.pi * u) ** 2
                * (0.55 + 0.38 * tone(t, 29))
            )
        elif kind == "impact":
            tap += tone(t, f * 0.56) * envelope(t, 0.003, 0.041)
        else:
            pause = int(len(t) * 0.5)
            tap[pause:] += 0.53 * tap[:-pause]
        return tap
    if kind == "projector":
        whir = (0.34 * tone(t, f) + 0.19 * tone(t, 2 * f) + 0.11 * noise(rng, t, 192, 3650)) * (
            0.92 + 0.19 * tone(t, 23.91)
        )
        whir += noise(rng, t, 530, 2100) * np.exp(-np.mod(t * 24, 1) * 18) * 0.33
        return whir * np.minimum(1, t / 0.16) * np.minimum(1, (d - t) / 0.12)
    if kind == "applause":
        clap = noise(rng, t, 620, 5900) + 0.77 * noise(rng, t, 260, 1220)
        impulse = np.zeros(len(t))
        times = rng.integers(0, len(t), size=max(1, int(68 * d)))
        np.add.at(impulse, times, rng.uniform(0.36, 1.32, len(times)))
        pulse = envelope(np.arange(round(0.11 * SR)) / SR, 0.0013, 0.013)
        return clap * signal.fftconvolve(impulse, pulse)[: len(t)] * np.minimum(1, (d - t) / 0.29)
    if kind == "jump":
        return tone(t, f * (1 + t * 1.24)) * envelope(t, 0.012, 0.052)
    if kind == "chime":
        return (
            tone(t, f)
            + 0.26 * tone(t, 2.006 * f) * np.exp(-5 * t)
            + 0.16 * tone(t, 3.933 * f) * np.exp(-9 * t)
        ) * envelope(t, 0.003, 0.31)
    if kind == "bell":
        y = (tone(t, f) + 0.31 * tone(t, 2.013 * f) + 0.13 * tone(t, 3.92 * f)) * np.exp(-5 * u)
    elif kind == "pluck":
        y = (tone(t, f) + 0.36 * tone(t, 2 * f) + 0.18 * tone(t, 3 * f)) * np.exp(-6 * u)
    elif kind == "pop":
        y = tone(t, f * (1.9 - 0.83 * u)) * np.exp(-6 * u)
    elif kind == "motor":
        y = (np.sin(2 * np.pi * f * t + 0.9 * np.sin(t * 35)) + 0.4 * tone(t, 1.98 * f)) * np.sqrt(
            np.sin(np.pi * u)
        )
    elif kind == "swish":
        y = noise(rng, t, 95, min(15500, 2 * f + 180)) * np.sin(np.pi * u) ** 2 * 0.52
    else:
        y = (tone(t, f) + tone(t, f * 1.005)) * 0.5 * np.sin(np.pi * u)
    return y * np.minimum(1, t / 0.004) * np.minimum(1, (d - t) / 0.008)


def instrument(rng, style, midi):
    f = 440 * 2 ** ((midi - 69) / 12)
    if style == "glass":
        return effect(rng, "chime", f, 1.46)
    if style == "bass":
        t = np.arange(round(0.48 * SR)) / SR
        y = (
            tone(t, f)
            + 0.47 * tone(t, f * 2.002)
            + 0.22 * tone(t, 3.008 * f)
            + 0.09 * tone(t, 4 * f)
        ) * envelope(t, 0.005, 0.112)
        return y + 0.35 * noise(rng, t, 210, 840) * envelope(t, 0.0009, 0.016)
    if style == "marimba":
        t = np.arange(round(0.6 * SR)) / SR
        return (
            tone(t, f)
            + 0.31 * tone(t, 3.96 * f) * np.exp(-t * 14)
            + 0.13 * tone(t, f * 5.31) * np.exp(-t * 17)
        ) * envelope(t, 0.0013, 0.122)
    t = np.arange(round(0.88 * SR)) / SR
    y = (
        0.56 * tone(t, f)
        + 0.44 * tone(t, f * 1.003)
        + 0.335 * tone(t, f * 2.003) * np.exp(-t * 3)
        + 0.179 * tone(t, f * 3.018) * np.exp(-t * 6)
    ) * envelope(t, 0.005, 0.202)
    return y + 0.13 * noise(rng, t, 630, 1670) * envelope(t, 0.001, 0.012)


def compose(bus, shots, rng):
    # Fit whole bars to the edit, hold a rest before the last shot, resolve on its action.
    duration = len(bus) / SR
    end = min(duration - 0.35, max(duration - 1.65, 0.67 * duration, shots[-1]["beat"]))
    if duration < 2:
        end = duration * 0.62
    count = max(1, round(end / rng.uniform(1.86, 2.30)))
    beat = end / (4 * count)
    shift = int(rng.choice([-3, -1, 0, 2, 4]))
    harmony = [
        (43, [59, 62, 64, 69]),
        (40, [55, 59, 62, 66]),
        (45, [55, 60, 64, 67]),
        (38, [54, 60, 62, 69]),
    ]
    order = [0, 1, 2, 3] if rng.random() < 0.5 else [0, 2, 1, 3]
    cache = {}

    def note(at, key, gain, pan, style):
        if (style, key) not in cache:
            cache[style, key] = instrument(rng, style, key + shift)
        send(bus, at, cache[style, key], gain, pan)

    brush_t = np.arange(round(0.13 * SR)) / SR
    for bar in range(count):
        root, chord = harmony[order[bar % 4]]
        at = bar * 4 * beat
        for offset in (0, 2):
            note(at + offset * beat, root + (7 if offset else 0), 0.059, -0.12, "bass")
        for offset in (1, 3):
            if bar == count - 1 and offset == 3:
                continue
            for i, k in enumerate(chord):
                note(at + offset * beat + 0.009 * i, k, 0.015, (i - 1.6) * 0.19, "felt")
            brush = noise(rng, brush_t, 2700, 9200) * envelope(brush_t, 0.006, 0.04)
            send(bus, at + offset * beat, brush, 0.008, 0.38)
        if bar % 2 == 0:
            motif = [2, 3, 1, 0] if rng.random() < 0.5 else [0, 1, 2, 1]
            for i, off in enumerate((0, 0.67, 1, 2)):
                note(at + off * beat, chord[motif[i]] + 12, 0.035, 0.28 * (-1) ** i, "marimba")
    for i, k in enumerate((43, 55, 59, 62, 67, 71, 74, 79)):
        note(
            end + 0.031 * i,
            k,
            0.046 if i < 2 else 0.025,
            0.32 * math.sin(2.633 * i),
            "glass" if i > 5 else "felt",
        )


def reverb(bus, rng, decay, mix):
    t = np.arange(round(0.64 * SR)) / SR
    for channel in range(2):
        ir = noise(rng, t, 250, 6600) * envelope(t, 0.013, decay)
        ir[t < 0.015] = 0
        wet = signal.fftconvolve(bus[:, channel], (ir / np.linalg.norm(ir)).astype(np.float32))
        bus[:, channel] += wet[: len(bus)] * mix


def mix(work, shots, events, options, seed):
    voice = np.load(work / "voice.npy", allow_pickle=False)
    n = len(voice)
    # Smooth gains around speech, with different reductions for music and transients.
    frames = np.pad(voice, (0, (-n) % 100)).reshape(-1, 100)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    window = signal.windows.hann(165)
    duck = signal.fftconvolve(np.clip(rms / 0.032, 0, 1), window / window.sum(), mode="same")
    duck = np.repeat(duck, 100)[:n, None]
    out = np.repeat(voice[:, None], 2, axis=1)
    bus = np.zeros_like(out)
    if options["music"]:
        rng = np.random.default_rng(seed)
        compose(bus, shots, rng)
        reverb(bus, rng, 0.136, 0.185)
        out += bus * (1 - 0.56 * duck)
        bus.fill(0)
    if options["effects"]:
        rng = np.random.default_rng(seed + 1)
        for at, kind, f, d, g, p in events:
            send(bus, at, effect(rng, kind, f, d), g, p)
        reverb(bus, rng, 0.101, 0.224)
        out += bus * (1 - 0.37 * duck)
    for channel in range(2):
        fade(out[::-1, channel], 0.012)
        fade(out[:, channel], 0.14)
    # Preserve transient detail below the limiter. FFmpeg measures the final programme.
    peaks = np.abs(out)
    out = np.where(peaks > 0.89, np.sign(out) * (0.89 + 0.1 * np.tanh((peaks - 0.89) / 0.1)), out)
    with wave.open(str(work / "mix.wav"), "wb") as target:
        target.setparams((2, 2, SR, 0, "NONE", ""))
        target.writeframes((out * 32767).astype("<i2").tobytes())
