"""Audio contract. Opt into the model integration test with PR_SHORT_TEST_MODELS=1."""

import copy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import short
import sound
import soundtrack
import voice_models


class AudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.cfg = copy.deepcopy(short.DEFAULTS)

    def test_show_config_is_read_only_and_toggles_persist(self):
        path = self.work / "settings.json"
        del self.cfg["audio"]
        self.cfg["tts"].update(voice="Daniel", rate=170)
        short.write(path, self.cfg)
        before = path.read_bytes()

        def config(*args):
            with (
                patch.object(short, "CONFIG", path),
                patch.object(sys, "argv", ["short", "config", *args]),
                patch.object(short, "emit"),
            ):
                short.main()

        config()
        self.assertEqual(path.read_bytes(), before)
        config("--music", "off")
        cfg = short.read(path)
        self.assertEqual(cfg["audio"], dict(music=False, effects=True))
        self.assertEqual(cfg["tts"], self.cfg["tts"])
        config("--language", "ru", "--effects", "off")
        cfg = short.read(path)
        self.assertEqual(cfg["audio"], dict(music=False, effects=False))
        self.assertEqual(sound.narrator(cfg), ("silero", "aidar"))

    def test_existing_settings_and_explicit_choices(self):
        path = self.work / "settings.json"
        del self.cfg["audio"]
        self.cfg["tts"]["rate"] = 164
        short.write(path, self.cfg)
        with patch.object(short, "CONFIG", path):
            cfg = short.settings()
            self.assertEqual(cfg["audio"], {"music": True, "effects": True})
            self.assertEqual(cfg["tts"]["rate"], 164)
            for tag, expected in [
                ("en", ("kokoro", "bm_george")),
                ("en-US", ("kokoro", "bm_george")),
                ("ru-RU", ("silero", "aidar")),
                ("ru", ("silero", "aidar")),
            ]:
                cfg["language"] = tag
                self.assertEqual(sound.narrator(cfg), expected)
            cfg["tts"]["voice"] = "xenia"
            self.assertEqual(sound.narrator(cfg), ("silero", "xenia"))
            with (
                patch.object(sound.sys, "platform", "darwin"),
                patch.object(sound.shutil, "which", return_value="/usr/bin/say"),
                patch.object(sound.sp, "check_output", return_value="Milena  ru_RU  # Hello\n"),
            ):
                cfg["tts"]["voice"] = "Milena"
                self.assertEqual(sound.narrator(cfg), ("say", "Milena"))
            cfg["tts"].update(provider="openai", voice="nova")
            self.assertEqual(sound.narrator(cfg), ("openai", "nova"))
            self.assertEqual(short.read(path), self.cfg)

    def test_other_languages_use_installed_system_voices(self):
        self.cfg["language"] = "es"
        with (
            patch.object(sound.sys, "platform", "darwin"),
            patch.object(sound.shutil, "which", return_value="/usr/bin/say"),
            patch.object(sound.sp, "check_output", return_value="Mónica   es_ES   # Hola\n"),
        ):
            self.assertEqual(sound.narrator(self.cfg), ("say", "Mónica"))

    def test_no_download_or_api_on_missing_local_model(self):
        with (
            patch.object(voice_models, "MODEL_DIR", self.work),
            patch.object(voice_models.sp, "run", side_effect=AssertionError),
            patch.object(sound, "build_opener", side_effect=AssertionError),
        ):
            for file in voice_models.FILES:
                with self.assertRaisesRegex(ValueError, "Missing local model"):
                    voice_models.asset(file)
                (self.work / file).write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "checksum"):
                    voice_models.asset(file)
            with patch.object(voice_models, "load", side_effect=ValueError("No model")):
                with self.assertRaisesRegex(ValueError, "No model"):
                    sound.synthesize(self.work / "t.wav", "Hello", self.cfg, "bm_george")

    def test_download_is_verified_before_replacing_cached_model(self):
        target = self.work / "voice"
        target.write_bytes(b"previous")
        spec = {"voice": ("https://example.invalid", hashlib.sha256(b"valid").hexdigest())}
        with (
            patch.object(voice_models, "MODEL_DIR", self.work),
            patch.object(voice_models, "FILES", spec),
            patch.object(voice_models.sp, "run") as download,
        ):
            download.side_effect = lambda args, **kw: Path(args[-1]).write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "checksum"):
                voice_models.install()
            self.assertEqual(target.read_bytes(), b"previous")
            download.side_effect = lambda args, **kw: Path(args[-1]).write_bytes(b"valid")
            voice_models.install()
            self.assertEqual(target.read_bytes(), b"valid")
            download.reset_mock()
            voice_models.install()
            download.assert_not_called()

    def test_cues_accept_short_and_legacy_events_and_follow_beats(self):
        shots = [dict(beat=0.8), dict(beat=2.8)]
        events = soundtrack.cues({"shots": shots, "sounds": []}, 4)
        self.assertEqual([row[0] for row in events], [0.8, 2.8])
        events = soundtrack.cues(
            {
                "sounds": [
                    [0.4, "paper"],
                    [1, "bell", 440, 0.3, 0.2],
                    [2, "click", 325, 0.1, 0.15, -0.5],
                ]
            },
            3,
        )
        self.assertEqual(events[0][1], "paper")
        self.assertEqual(events[1][-1], 0)
        self.assertEqual(events[2][-1], -0.5)
        for bad in (
            [2, "unknown"],
            [1, "bell", 300],
            [4, "paper"],
            [0.2, "bell", 440, 0.1, float("nan")],
        ):
            with self.assertRaises(ValueError):
                soundtrack.cues({"sounds": [bad]}, 3)

    def test_all_effects_have_finite_audio(self):
        for name, (freq, dur, _, _) in soundtrack.PRESETS.items():
            samples = soundtrack.effect(np.random.default_rng(42), name, freq, dur)
            self.assertEqual(len(samples), round(sound.SR * dur))
            self.assertTrue(np.all(np.isfinite(samples)), name)
            self.assertGreater(samples.std(), 0.001, name)

    def test_independent_buses_timing_and_repeatability(self):
        n = sound.SR * 2 + 37
        np.save(self.work / "voice.npy", np.zeros(n, np.float32))
        shots = [dict(beat=0.7), dict(beat=1.6)]
        events = soundtrack.cues({"shots": shots}, 2)

        def run(music, effects, seed=19):
            soundtrack.mix(self.work, shots, events, dict(music=music, effects=effects), seed)
            with wave.open(str(self.work / "mix.wav")) as audio:
                self.assertEqual(
                    (audio.getframerate(), audio.getnchannels(), audio.getnframes()), (48000, 2, n)
                )
                return np.frombuffer(audio.readframes(n), "<i2").reshape(-1, 2).astype(float)

        self.assertFalse(run(False, False).any())
        effects = run(False, True)
        self.assertFalse(effects[: int(sound.SR * 0.7)].any())
        self.assertGreater(effects[int(sound.SR * 0.7) :].std(), 15)
        score = run(True, False)
        self.assertGreater(score[: sound.SR // 2].std(), 15)
        self.assertFalse(np.array_equal(score, run(True, False, 4)))
        combined = run(True, True)
        self.assertTrue(np.array_equal(combined, run(True, True)))
        np.testing.assert_allclose(combined, score + effects, atol=2)
        self.assertGreater(np.std(combined[:, 0] - combined[:, 1]), 10)

    def test_ducking_reduces_the_music_under_speech(self):
        n = 2 * sound.SR

        def background(level):
            track = np.full(n, level, np.float32)
            np.save(self.work / "voice.npy", track)
            soundtrack.mix(self.work, [{"beat": 1.8}], [], dict(music=True, effects=False), 42)
            with wave.open(str(self.work / "mix.wav")) as f:
                out = np.frombuffer(f.readframes(n), "<i2").reshape(-1, 2)
            return out[12000:72000].std()

        self.assertLess(background(0.12), 0.55 * background(0))

    @unittest.skipUnless(
        os.getenv("PR_SHORT_TEST_MODELS") == "1", "needs cached weights and FFmpeg"
    )
    def test_real_local_narrators(self):
        cases = [
            ("en", "One change. Two tickets.", "bm_george"),
            ("ru", "Два комм+ита. Два фильма.", "aidar"),
        ]
        with patch.object(sound, "build_opener", side_effect=AssertionError):
            for lang, text, voice in cases:
                self.cfg["language"] = lang
                short.write(
                    self.work / "narration.json", dict(language=lang, lines=[dict(text=text)])
                )
                timing = sound.speech(self.work, self.cfg)
                self.assertEqual(timing["voice"], voice)
                self.assertEqual(timing["cues"][0]["text"], text.replace("+", ""))
                raw = np.load(self.work / "voice.npy")
                self.assertEqual(len(raw), round(timing["duration"] * sound.SR))
                self.assertGreater(raw.std(), 0.015)
                with patch.object(sound, "synthesize", side_effect=AssertionError):
                    self.cfg["audio"]["music"] = False
                    self.assertEqual(timing, sound.speech(self.work, self.cfg))
