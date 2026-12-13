"""Run with python -m unittest discover -s tests. No network or speech service."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import short
import movie
import autocommit
import sound
import source


class SkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "example"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / "shop.py").write_text("stock = 3\n")
        self.git("add", "shop.py")
        self.git("commit", "-qm", "Start")

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=self.repo,
        )

    def test_source_scopes_do_not_change_index(self):
        self.git("switch", "-qc", "feature")
        (self.repo / "shop.py").write_text("stock = 2\n")
        self.git("commit", "-qam", "Update stock")
        (self.repo / "cart.py").write_text("items = []\n")
        self.git("add", "cart.py")
        (self.repo / "cart.py").write_text("items = [5]\n")
        (self.repo / "notes.txt").write_text("New file")
        (self.repo / ".env").write_text("should stay private")
        before = self.git("status", "--porcelain")
        local = source.read(self.repo, "--local")
        branch = source.read(self.repo, "--branch")
        self.assertEqual({f["path"] for f in local["files"]}, {"cart.py", "notes.txt"})
        self.assertEqual({f["path"] for f in branch["files"]}, {"shop.py", "cart.py", "notes.txt"})
        self.assertIn("items = [5]", str(local))
        self.assertNotIn("should stay private", str(branch))
        self.assertEqual(before, self.git("status", "--porcelain"))

    def test_binary_notice_in_source_text_is_not_a_binary_patch(self):
        (self.repo / "shop.py").write_text('message = "Binary files a/test and b/test differ"\n')
        (self.repo / "image.dat").write_bytes(b"\x00\x01")
        self.git("add", "image.dat")
        data = source.read(self.repo, "--local")
        self.assertEqual([f["path"] for f in data["files"]], ["shop.py"])
        self.assertIn("Binary files", data["files"][0]["patch"])

    def test_commit_ignores_newer_edits_and_untracked_files(self):
        (self.repo / "shop.py").write_text("stock = 22\n")
        self.git("commit", "-qam", "Increase stock")
        head = self.git("rev-parse", "HEAD").decode().strip()
        (self.repo / "shop.py").write_text("stock = 33\n")
        self.git("commit", "-qam", "Update later")
        (self.repo / "shop.py").write_text("stock = 44\n")
        (self.repo / "new.py").write_text("stock = 55\n")
        doc = source.read(self.repo, "", commit=head[:9])
        self.assertEqual(doc["head"], head)
        self.assertEqual(doc, source.read(self.repo, "", commit="HEAD~1"))
        self.assertEqual(len(doc["files"]), 1)
        self.assertIn("+stock = 22", doc["files"][0]["patch"])
        self.assertNotIn("stock = 33", str(doc))
        self.assertNotIn("stock = 44", str(doc))

    def test_root_commit_and_review_labels(self):
        doc = source.read(self.repo, "", commit="HEAD")
        self.assertIsNone(doc["base"])
        shot = {"at": 0, "file": "shop.py", "symbol": "stock"}
        self.assertEqual(movie.evidence(doc, [shot])[0]["tag"], doc["head"][:8])
        for bad in [{}, dict(shot, file="ghost.py"), dict(shot, symbol="refund")]:
            with self.assertRaises(ValueError):
                movie.evidence(doc, [bad])

    def test_merge_uses_first_parent(self):
        self.git("switch", "-qc", "feature")
        (self.repo / "tip.py").write_text("tip = 10\n")
        self.git("add", "tip.py")
        self.git("commit", "-qm", "Side change")
        self.git("switch", "-q", "main")
        self.git("merge", "--no-ff", "-qm", "Merge feature", "feature")
        doc = source.read(self.repo, "", commit="HEAD")
        self.assertEqual(len(doc["parents"]), 2)
        self.assertEqual(doc["base"], self.git("rev-parse", "HEAD^1").decode().strip())
        self.assertEqual([x["path"] for x in doc["files"]], ["tip.py"])

    def test_remote_commit_does_not_depend_on_checkout(self):
        sha = "abcdef12" * 5
        row = dict(
            sha=sha,
            parents=[{"sha": "b" * 40}],
            commit={"message": "Prevent duplicate orders"},
            files=[dict(filename="cart.py", patch="@@ -0,0 +1 @@\n+if submitted: return")],
        )
        with patch.object(
            source.sp,
            "run",
            return_value=subprocess.CompletedProcess([], 0, json.dumps([row]).encode(), b""),
        ) as gh:
            a = source.read(self.root, "", commit="https://github.com/team/shop/commit/" + sha)
            b = source.read(self.root, "", commit="team/shop@" + sha[:8])
            self.assertEqual(a, b)
            self.assertTrue(all(call.args[0][:2] == ("gh", "api") for call in gh.call_args_list))
            with self.assertRaisesRegex(ValueError, "identity changed"):
                source.read(self.root, "", commit="team/shop@bbbbbbb")

    def test_foreign_hook_is_untouched(self):
        hook = self.repo / ".git" / "hooks" / "post-commit"
        hook.write_text("#!/bin/sh\necho mine\n")
        before = hook.read_bytes()
        with patch.object(autocommit.sp, "run", return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(ValueError, "Existing post-commit"):
                autocommit.configure(self.repo, hook, self.root / "state", None, None)
        self.assertEqual(hook.read_bytes(), before)
        self.assertFalse(autocommit.owned(hook, self.root / "state"))

    def test_empty_input(self):
        with self.assertRaisesRegex(ValueError, "No usable changes"):
            source.read(self.repo, "--local")

    def test_pr_routes_match_and_use_published_diff(self):
        url = "https://github.com/owner/example/pull/42"
        ids = {"headRefOid": "head", "baseRefOid": "base"}
        info = dict(url=url, title="Update stock", body="", number=42, **ids)
        diff = "diff --git a/shop.py b/shop.py\n@@ -1 +1 @@\n-stock = 3\n+stock = 2\n"

        def gh(args, **opts):
            self.assertEqual(args[0], "gh")
            if args[2] == "diff":
                out = diff
            else:
                out = json.dumps(info if "title" in args[-1] else ids)
            return subprocess.CompletedProcess(args, 0, out.encode(), b"")

        with patch.object(source.sp, "run", side_effect=gh):
            inputs = [source.read(self.repo, x) for x in (url, "42", "")]
        self.assertEqual(inputs[0], inputs[1])
        self.assertEqual(inputs[0], inputs[2])
        self.assertEqual(inputs[0]["files"][0]["path"], "shop.py")

    def test_redact_and_decode_names(self):
        self.assertNotIn("hidden-value", source.clean('password = "hidden-value"'))
        self.assertEqual(
            source.names_for_header(r'"a/\320\260.py" "b/\320\260.py"'), ("а.py", "а.py")
        )

    def test_unavailable_voice_cannot_fall_back_to_api(self):
        with (
            patch.object(sound.sp, "check_output", return_value="Daniel   en_GB   # Hello\n"),
            patch.object(sound, "build_opener", side_effect=AssertionError),
        ):
            with self.assertRaisesRegex(ValueError, "No matching local voice"):
                sound.local_voice({"language": "zz", "tts": {"provider": "local"}})

    def test_api_receives_only_the_line_and_voice_parameters(self):
        cfg = {"language": "en", "tts": {"provider": "openai"}}
        with (
            patch.dict(os.environ, OPENAI_API_KEY="test-placeholder"),
            patch.object(sound, "build_opener") as client,
        ):
            client.return_value.open.return_value = io.BytesIO(b"RIFF" + b"0" * 128)
            sound.synthesize(self.root / "line.wav", "Hello", cfg, "onyx")
            request = client.return_value.open.call_args[0][0]
            self.assertEqual(json.loads(request.data)["input"], "Hello")
            self.assertEqual(
                set(json.loads(request.data)),
                {"model", "input", "voice", "response_format", "instructions"},
            )
            self.assertNotIn(b"placeholder", request.data)

    def test_export_never_overwrites_an_existing_video(self):
        existing = self.root / "clip.mp4"
        existing.write_bytes(b"first")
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
            (job / name).write_bytes(b"new")
        short.write(job / "validated.json", {"files": short.fingerprint(job)})
        with self.assertRaises(FileExistsError):
            short.finish(job, existing)
        self.assertEqual(existing.read_bytes(), b"first")
        self.assertTrue(job.exists())
