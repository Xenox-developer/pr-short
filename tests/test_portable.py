"""Provider contracts and portability tests. External requests are simulated."""

import argparse
from contextlib import redirect_stderr
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent
import autocommit
import install
import movie
import paths
import screenplay
import short
import sound
import source


def select(*args, hook=False):
    parser = argparse.ArgumentParser()
    agent.options(parser, hook=hook)
    return agent.select(parser.parse_args(args))


class PortableTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.image = self.root / "preview.jpg"
        self.image.write_bytes(b"jpeg")
        self.env = patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "one",
                "ANTHROPIC_API_KEY": "two",
                "GEMINI_API_KEY": "three",
                "PR_SHORT_API_KEY": "four",
                "PR_SHORT_BASE_URL": "https://example.invalid/v1",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_api_contracts_keep_credentials_separate(self):
        cases = {
            "openai": ("api.openai.com", "Bearer one"),
            "gemini": ("generativelanguage.googleapis.com", "Bearer three"),
            "compatible": ("example.invalid", "Bearer four"),
            "ollama": ("127.0.0.1", None),
            "anthropic": ("api.anthropic.com", None),
        }
        for kind, (host, auth) in cases.items():
            with self.subTest(kind=kind), patch.object(agent, "build_opener") as client:
                spec = select("--agent", kind, "--model", "example", "--vision")
                msg = json.dumps({"ok": True})
                response = (
                    {"content": [{"type": "text", "text": msg}]}
                    if kind == "anthropic"
                    else {"choices": [{"message": {"content": msg}}]}
                )
                client.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
                self.assertEqual(
                    agent.ask(spec, self.root, "review", "test", self.image), {"ok": True}
                )
                req = client.return_value.open.call_args[0][0]
                self.assertEqual(agent.urlsplit(req.full_url).hostname, host)
                self.assertEqual(req.get_header("Authorization"), auth)
                body = json.loads(req.data)
                self.assertEqual(body["model"], "example")
                item = body["messages"][0]["content"][1]
                if kind == "anthropic":
                    self.assertTrue(req.full_url.endswith("/v1/messages"))
                    self.assertEqual(req.get_header("X-api-key"), "two")
                    self.assertEqual(item["source"]["data"], "anBlZw==")
                else:
                    self.assertTrue(req.full_url.endswith("/chat/completions"))
                    self.assertEqual(item["image_url"]["url"], "data:image/jpeg;base64,anBlZw==")
                self.assertIsNone(client.call_args.args[0].redirect_request())

    def test_errors_exclude_server_response_and_credentials(self):
        spec = select("--agent", "openai", "--model", "demo")
        with patch.object(agent, "build_opener") as client:
            client.return_value.open.side_effect = HTTPError("private", 401, "secret", {}, None)
            with self.assertRaises(agent.StageError) as err:
                agent.ask(spec, self.root, "scene", "private source")
            self.assertIn("401", str(err.exception))
            self.assertNotIn("secret", str(err.exception))
            self.assertNotIn("private", str(err.exception))
            client.return_value.open.side_effect = None
            client.return_value.open.return_value = io.BytesIO(b'{"choices":[]}')
            with self.assertRaises(agent.StageError):
                agent.ask(spec, self.root, "scene", "private source")

    def test_no_implicit_provider_or_insecure_api(self):
        for url in ["", "http://example.org", "https://a:b@example.org", "https://host?q=token"]:
            with self.assertRaises(ValueError):
                agent.endpoint(url)
        self.assertEqual(agent.endpoint("http://[::1]:8000/v1/"), "http://[::1]:8000/v1")
        self.assertFalse(select("--agent", "ollama", "--model", "llama")["vision"])
        with self.assertRaises(ValueError):
            select("--agent", "gemini")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            select("--agent", "paste", hook=True)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            select("--model", "example")

    def test_command_receives_json_on_stdin(self):
        script = self.root / "my helper.py"
        script.write_text(
            'import sys,json\nm=json.load(sys.stdin)\nprint(json.dumps([m] if m["stage"]=="bad" else m))'
        )
        spec = select("--agent", "command", "--executable", str(script))
        payload = agent.ask(spec, self.root, "scene", "$HOME Привет", self.image)
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["image_jpeg_base64"], "anBlZw==")
        self.assertTrue(payload["prompt"].endswith("$HOME Привет"))
        with self.assertRaises(agent.StageError):
            agent.ask(spec, self.root, "bad", "test")

    def test_paste_is_local(self):
        with (
            patch.object(agent, "build_opener", side_effect=AssertionError),
            patch.object(sys, "stdin", io.StringIO('```json\n{"ok":true}\n```\nEND\n')),
            redirect_stderr(io.StringIO()),
        ):
            self.assertTrue(agent.ask(select("--agent", "paste"), self.root, "scene", "test")["ok"])
            self.assertTrue((self.root / "prompt.txt").read_text().endswith("test"))

    def test_patch_without_git_filters_sensitive_files(self):
        path = self.root / "input.patch"
        path.write_text(
            "diff --git a/.env b/.env\n+hidden\n"
            'diff --git a/app.py b/app.py\n+ok=1\n+password="hidden"\n'
        )
        with patch.object(source.sp, "run", side_effect=AssertionError):
            src = source.read(self.root, "", patch_file=path)
            self.assertEqual(src["omitted"], 1)
            self.assertNotIn("hidden", str(src))
            self.assertEqual(movie.evidence(src, [dict(at=0, file="app.py")])[0]["tag"], "patch")
            with self.assertRaises(ValueError):
                source.read(self.root, "--local", patch_file=path)

    def test_standalone_run_routes_through_the_shared_pipeline(self):
        path = self.root / "input.patch"
        path.write_text("diff --git a/a b/a\n+test\n")
        with (
            patch.object(short, "CONFIG", self.root / "cfg"),
            patch.object(screenplay, "generate") as gen,
            patch.object(
                sys,
                "argv",
                [
                    "short",
                    "run",
                    "--agent",
                    "ollama",
                    "--model",
                    "llama",
                    "--patch",
                    str(path),
                    "--language",
                    "ru",
                    "--output",
                    "film.mp4",
                ],
            ),
        ):
            short.main()
            src, cfg, _, spec = gen.call_args.args
            self.assertEqual(
                (src["mode"], cfg["language"], spec["kind"]), ("patch", "ru", "ollama")
            )
            self.assertEqual(short.settings()["language"], "en")

    def test_espeak_fallback_is_local_and_language_bound(self):
        cfg = {"language": "es-MX", "tts": {"provider": "local", "voice": None, "rate": 158}}
        with (
            patch.object(sound.sys, "platform", "win32"),
            patch.object(sound.shutil, "which", return_value="espeak-ng.exe"),
            patch.object(
                sound.sp, "check_output", return_value=" 5 es -- Spanish\n 5 es-419 -- Spanish\n"
            ),
            patch.object(sound.sp, "run") as call,
        ):
            self.assertEqual(sound.narrator(cfg), ("espeak", "es"))
            sound.synthesize(self.root / "line.wav", "¿Hola?", cfg, "es")
            self.assertEqual(call.call_args.kwargs["input"], "¿Hola?".encode())
            cfg["language"] = "zz"
            with self.assertRaises(ValueError):
                sound.narrator(cfg)

    def test_skill_layout_and_runtime_precedence(self):
        with (
            patch.object(Path, "home", return_value=self.root),
            patch.dict(os.environ, {}, clear=True),
        ):
            self.assertEqual(paths.state_root(), self.root / ".pr-short")
            os.environ["CODEX_HOME"] = str(self.root / "codex")
            self.assertEqual(paths.state_root(), self.root / "codex/pr-short")
            (self.root / ".pr-short").mkdir()
            self.assertEqual(paths.state_root(), self.root / ".pr-short")
            os.environ["PR_SHORT_HOME"] = str(self.root / "shared")
            self.assertEqual(paths.state_root(), self.root / "shared")
            for target in ("codex", "agents", "claude", "gemini"):
                dest = install.target_dir(target, None)
                install.register(dest)
                self.assertTrue((dest / "scripts/pr_short.py").is_file())
                self.assertTrue((dest / "SKILL.md").is_file())
                self.assertFalse((dest / "settings.json").exists())
                with self.assertRaises(ValueError):
                    install.register(dest)
            self.assertIsNone(install.target_dir("runtime", None))

    def test_hook_pins_endpoint_without_credentials(self):
        repo = self.root / "demo"
        hook = repo / ".git/hooks/post-commit"
        hook.parent.mkdir(parents=True)
        state = self.root / "state"
        spec = select("--agent", "compatible", "--model", "llama", hook=True)
        with (
            patch.object(autocommit.sp, "run") as call,
            patch.object(agent, "select", return_value=spec),
        ):
            call.return_value.returncode = 1
            autocommit.configure(repo, hook, state, self.root / "out", None)
        cfg = json.loads((state / "config.json").read_text())
        self.assertEqual(cfg["agent"]["base"], os.environ["PR_SHORT_BASE_URL"])
        self.assertNotIn("four", json.dumps(cfg) + hook.read_text())
        self.assertNotIn(b"\r\n", hook.read_bytes())

    def test_old_hook_uses_pinned_cli(self):
        job = dict(repo="unused", output=str(self.root), codex="/old/bin/codex")
        with (
            patch.object(source, "read", return_value={"head": "aaa"}),
            patch.object(screenplay, "generate") as gen,
            patch.object(short, "CONFIG", self.root / "settings"),
        ):
            screenplay.produce(job, "aaa")
            self.assertEqual(gen.call_args.args[-1]["executable"], job["codex"])

    def test_export_without_hard_links(self):
        job = self.root / "job"
        job.mkdir()
        for name in (
            "scene.mjs",
            "direction.json",
            "timing.json",
            "candidate.mp4",
            "voice.npy",
            "narration.json",
        ):
            (job / name).write_bytes(b"movie")
        short.write(
            job / "validated.json",
            dict(files=short.fingerprint(job), seconds=1, frames=30, bytes=5, audio_db=-16),
        )
        out = self.root / "review.mp4"
        with (
            patch.object(short.os, "link", side_effect=OSError(errno.ENOTSUP, "unsupported")),
            patch.object(short, "emit"),
        ):
            out.write_bytes(b"preserve")
            with self.assertRaises(FileExistsError):
                short.finish(job, out)
            self.assertEqual(out.read_bytes(), b"preserve")
            out.unlink()
            short.finish(job, out)
            self.assertEqual(out.read_bytes(), b"movie")
            self.assertFalse(job.exists())

    def test_ffmpeg_stereo_padding_matches_frame_count(self):
        track = self.root / "audio.m4a"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=400:duration=1,aformat=channel_layouts=stereo:sample_rates=48000",
                "-af",
                movie.audio_filter(46, 30),
                "-c:a",
                "aac",
                track,
            ],
            check=True,
        )
        stream = json.loads(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_streams", "-of", "json", track]
            )
        )["streams"][0]
        self.assertEqual((stream["channels"], stream["sample_rate"]), (2, "48000"))
        self.assertAlmostEqual(float(stream["duration"]), 46 / 30, delta=0.025)
