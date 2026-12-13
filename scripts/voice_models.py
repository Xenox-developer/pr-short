"""Local narrators. Only the explicit setup command can download model files."""

from functools import lru_cache
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import wave

import numpy as np

MODEL_DIR = (
    Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve() / "pr-short" / "models"
)
BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": (
        BASE + "kokoro-v1.0.onnx",
        "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    ),
    "voices-v1.0.bin": (
        BASE + "voices-v1.0.bin",
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
    "v5_6_ru.pt": (
        "https://models.silero.ai/models/tts/ru/v5_6_ru.pt",
        "04cc9b1d08ce38bcaa9d02c488d80d3e6806d17f7eaa7c95982f36a3cbf50b2e",
    ),
}
DEFAULTS = {"en": ("kokoro", "bm_george"), "ru": ("silero", "aidar")}
SILERO_VOICES = ("aidar", "baya", "kseniya", "xenia", "eugene")


def verify(path, expected):
    if not path.is_file() or path.is_symlink():
        raise ValueError(
            f"Missing local model {path.name}. Run scripts/short models or choose --provider say."
        )
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(
                f"Invalid checksum for {path.name}. Run scripts/short models to repair it."
            )
    return path


def install():
    MODEL_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, (url, sha) in FILES.items():
        dest = MODEL_DIR / name
        try:
            verify(dest, sha)
        except ValueError:
            print("Downloading", name, file=sys.stderr, flush=True)
            with tempfile.TemporaryDirectory(dir=MODEL_DIR) as tmp:
                part = Path(tmp) / name
                sp.run(
                    [
                        "curl",
                        "--disable",
                        "--fail",
                        "--location",
                        "--silent",
                        "--show-error",
                        "--proto",
                        "=https",
                        "--proto-redir",
                        "=https",
                        "--connect-timeout",
                        "30",
                        "--max-time",
                        "1200",
                        "--retry",
                        "2",
                        url,
                        "--output",
                        str(part),
                    ],
                    check=True,
                )
                verify(part, sha).replace(dest)


def asset(name):
    return str(verify(MODEL_DIR / name, FILES[name][1]))


@lru_cache(maxsize=1)
def load(engine):
    # A Torch package contains Python modules. Check the pinned digest before importing any of them.
    try:
        if engine == "silero":
            import torch

            torch.set_num_threads(4)
            return torch.package.PackageImporter(asset("v5_6_ru.pt")).load_pickle(
                "tts_models", "model"
            )
        if engine == "kokoro":
            import onnxruntime as rt
            from kokoro_onnx import Kokoro

            options = rt.SessionOptions()
            options.intra_op_num_threads = 4
            options.inter_op_num_threads = 1
            session = rt.InferenceSession(
                asset("kokoro-v1.0.onnx"), options, providers=["CPUExecutionProvider"]
            )
            return Kokoro.from_session(session, asset("voices-v1.0.bin"))
    except ImportError as e:
        raise ValueError(
            f"Missing dependency for {engine}. Install requirements.txt in the skill environment."
        ) from e
    raise ValueError("Unknown local speech model")


def check(engine, voice):
    model = load(engine)
    names = model.get_voices() if engine == "kokoro" else model.speakers
    if voice not in names:
        raise ValueError(
            f"Unknown {engine} voice {voice}. Choose --voice auto or a matching voice."
        )


def speech(dest, text, engine, voice, rate):
    check(engine, voice)
    model = load(engine)
    speed = rate / 158
    if engine == "kokoro":
        data, sr = model.create(
            text,
            voice=voice,
            speed=speed,
            lang="en-gb" if voice[0] == "b" else "en-us",
            trim=False,
            sentence_pause=0.25,
            clause_pause=0.11,
        )
    else:
        sr = 48000
        data = (
            model.apply_tts(text=text, speaker=voice, sample_rate=sr, put_accent=True, put_yo=True)
            .detach()
            .cpu()
            .numpy()
        )
    samples = np.asarray(data).reshape(-1)
    if not len(samples) or not np.isfinite(samples).all():
        raise ValueError(f"Invalid audio from {engine}")
    with wave.open(str(dest), "wb") as w:
        w.setparams((1, 2, sr, 0, "NONE", ""))
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
