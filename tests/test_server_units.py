"""Tests for the Lecture Tab Transcriber backend (stdlib unittest).

Run: python3 -m unittest discover -s tests -v
"""

import http.client
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

# Make server.py importable regardless of cwd.
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


# --------------------------------------------------------------------------- #
# Task 1 — pure functions
# --------------------------------------------------------------------------- #


class TestPureFunctions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_make_session_folder_basic(self):
        folder = server.make_session_folder("My Lecture / Part 2", self.base)
        self.assertTrue(folder.exists() and folder.is_dir())
        self.assertEqual(folder.parent, self.base)
        self.assertRegex(
            folder.name,
            r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_My_Lecture___Part_2",
        )

    def test_make_session_folder_collision_suffix(self):
        # Freeze the timestamp so both calls collide on the same name.
        fixed = "2026-06-18_10-00-00"
        with mock.patch.object(server, "datetime") as dt:
            dt.now.return_value.strftime.return_value = fixed
            a = server.make_session_folder("Same", self.base)
            b = server.make_session_folder("Same", self.base)
        self.assertNotEqual(a, b)
        self.assertTrue(a.exists() and b.exists())

    def test_make_session_folder_empty_title(self):
        folder = server.make_session_folder("   ", self.base)
        self.assertRegex(folder.name, r"_Lecture$")

    def test_cleanup_audio_deletes_only_audio(self):
        d = self.base
        for name in ("recording.webm", "audio.wav", "transcript.txt",
                     "transcript.srt", "notes.md"):
            (d / name).write_text("x")
        deleted = server.cleanup_audio(d)
        self.assertFalse((d / "recording.webm").exists())
        self.assertFalse((d / "audio.wav").exists())
        self.assertTrue((d / "transcript.txt").exists())
        self.assertTrue((d / "transcript.srt").exists())
        self.assertTrue((d / "notes.md").exists())
        self.assertEqual(len(deleted), 2)

    def test_cleanup_audio_missing_wav_ok(self):
        (self.base / "recording.webm").write_text("x")
        deleted = server.cleanup_audio(self.base)  # no audio.wav present
        self.assertEqual(len(deleted), 1)
        self.assertFalse((self.base / "recording.webm").exists())

    def test_collect_results(self):
        (self.base / "notes.md").write_text("# Notes\nhello", encoding="utf-8")
        (self.base / "transcript.txt").write_text("hello world", encoding="utf-8")
        data = server.collect_results(self.base)
        self.assertEqual(data["notes"], "# Notes\nhello")
        self.assertEqual(data["transcript"], "hello world")
        self.assertEqual(data["folder"], str(self.base))

    def test_collect_results_missing_raises(self):
        with self.assertRaises(FileNotFoundError):
            server.collect_results(self.base)

    def test_build_transcribe_cmd_is_injection_safe(self):
        cmd = server.build_transcribe_cmd(
            "/x/recording.webm", "My Lecture; rm -rf / & Part/2", "large-v3-turbo", "auto"
        )
        self.assertEqual(cmd[0], server.TRANSCRIBE_SH)
        self.assertEqual(cmd[1], "/x/recording.webm")
        # The dangerous title is a single argv element, never split/escaped.
        title_idx = cmd.index("--title") + 1
        self.assertEqual(cmd[title_idx], "My Lecture; rm -rf / & Part/2")
        self.assertEqual(cmd[cmd.index("--model") + 1], "large-v3-turbo")
        self.assertEqual(cmd[cmd.index("--lang") + 1], "auto")

    def test_build_transcribe_cmd_sanitizes_model_lang(self):
        cmd = server.build_transcribe_cmd("/x/a.webm", "T", "bad;model name", "e n;")
        self.assertEqual(cmd[cmd.index("--model") + 1], "badmodelname")
        self.assertEqual(cmd[cmd.index("--lang") + 1], "en")

    # -- uploaded-transcript helpers -------------------------------------- #

    def test_write_transcript_session_creates_files(self):
        d = server.write_transcript_session(
            "My Backend Talk", "hello transcript body", self.base,
            source_filename="tactiq-free-transcript-abc.txt",
        )
        self.assertTrue(d.exists())
        self.assertEqual((d / "transcript.txt").read_text(encoding="utf-8"),
                         "hello transcript body")
        meta = server.read_meta(d)
        self.assertEqual(meta["status"], "pending")
        self.assertEqual(meta["kind"], "uploaded_transcript")
        self.assertEqual(meta["title"], "My Backend Talk")
        self.assertEqual(meta["source_filename"], "tactiq-free-transcript-abc.txt")
        self.assertEqual(meta["chars"], len("hello transcript body"))

    def test_read_meta_missing_returns_none(self):
        self.assertIsNone(server.read_meta(self.base))

    def test_parse_multipart_text_and_file(self):
        boundary = "XYZbound"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="title"',
            "",
            "My Talk",
            f"--{boundary}",
            'Content-Disposition: form-data; name="transcript"; filename="a.txt"',
            "Content-Type: text/plain",
            "",
            "hello body",
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts).encode()
        fields = server.parse_multipart(
            f"multipart/form-data; boundary={boundary}", body)
        self.assertEqual(fields["title"].value, "My Talk")
        self.assertIsNone(fields["title"].filename)
        self.assertEqual(fields["transcript"].filename, "a.txt")
        self.assertEqual(fields["transcript"].value, "hello body")

    def test_parse_multipart_no_boundary(self):
        self.assertEqual(server.parse_multipart("multipart/form-data", b"x"), {})

    def test_list_pending_only_pending_with_transcript(self):
        # 1) a valid pending session
        server.write_transcript_session("Pending One", "body one", self.base)
        # 2) a session marked notes_done -> excluded
        done = server.write_transcript_session("Done One", "body two", self.base)
        m = server.read_meta(done); m["status"] = "notes_done"
        (done / "meta.json").write_text(json.dumps(m), encoding="utf-8")
        # 3) a folder with meta but no transcript.txt -> excluded
        broken = server.make_session_folder("Broken", self.base)
        (broken / "meta.json").write_text(
            json.dumps({"status": "pending", "title": "Broken"}), encoding="utf-8")
        # 4) an unrelated folder (audio session) with no meta -> excluded
        server.make_session_folder("AudioOnly", self.base)

        pending = server.list_pending(self.base)
        titles = [p["title"] for p in pending]
        self.assertIn("Pending One", titles)
        self.assertNotIn("Done One", titles)
        self.assertNotIn("Broken", titles)
        self.assertEqual(len(pending), 1)

    def test_list_pending_missing_base_dir_ok(self):
        self.assertEqual(server.list_pending(self.base / "nope"), [])


# --------------------------------------------------------------------------- #
# Task 2 — worker thread (mock subprocess.run)
# --------------------------------------------------------------------------- #


def _fake_completed(returncode=0, stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stderr=stderr, stdout="")


class TestWorker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)
        server.sessions.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def _make_session(self, name, write_outputs=True):
        d = server.make_session_folder(name, self.base)
        (d / "recording.webm").write_text("audio-bytes")
        (d / "audio.wav").write_text("wav-bytes")
        if write_outputs:
            (d / "notes.md").write_text(f"# {name}", encoding="utf-8")
            (d / "transcript.txt").write_text(f"text {name}", encoding="utf-8")
            (d / "transcript.srt").write_text("1\n", encoding="utf-8")
        sid = name
        server.sessions[sid] = {"status": "queued", "folder": str(d), "error": None}
        return sid, d

    def test_success_collects_and_deletes_audio(self):
        sid, d = self._make_session("ok")
        with mock.patch.object(server.subprocess, "run", return_value=_fake_completed(0)):
            server.run_transcription(sid, d, d / "recording.webm", "ok", "m", "auto")
        self.assertEqual(server.sessions[sid]["status"], "done")
        self.assertEqual(server.sessions[sid]["notes"], "# ok")
        self.assertFalse((d / "recording.webm").exists())
        self.assertFalse((d / "audio.wav").exists())

    def test_failure_keeps_audio(self):
        sid, d = self._make_session("bad", write_outputs=False)
        with mock.patch.object(
            server.subprocess, "run", return_value=_fake_completed(1, "ffmpeg boom")
        ):
            server.run_transcription(sid, d, d / "recording.webm", "bad", "m", "auto")
        self.assertEqual(server.sessions[sid]["status"], "failed")
        self.assertIn("ffmpeg boom", server.sessions[sid]["error"])
        self.assertTrue((d / "recording.webm").exists())  # preserved for diagnosis

    def test_queue_processes_sequentially_and_survives_failure(self):
        order = []

        def fake_run(cmd, **kwargs):
            # cmd[1] is the audio path; its parent name identifies the session
            name = pathlib.Path(cmd[1]).parent.name
            order.append(name)
            return _fake_completed(1 if "fail" in name else 0)

        s_ok, d_ok = self._make_session("first_ok")
        s_fail, d_fail = self._make_session("second_fail", write_outputs=False)
        s_ok2, d_ok2 = self._make_session("third_ok")

        worker = server.start_worker()
        with mock.patch.object(server.subprocess, "run", side_effect=fake_run):
            server.transcribe_queue.put((s_ok, d_ok, d_ok / "recording.webm", "t", "m", "auto"))
            server.transcribe_queue.put((s_fail, d_fail, d_fail / "recording.webm", "t", "m", "auto"))
            server.transcribe_queue.put((s_ok2, d_ok2, d_ok2 / "recording.webm", "t", "m", "auto"))
            server.transcribe_queue.join()

        self.assertEqual(server.sessions[s_ok]["status"], "done")
        self.assertEqual(server.sessions[s_fail]["status"], "failed")
        self.assertEqual(server.sessions[s_ok2]["status"], "done")  # continued after failure
        self.assertEqual(len(order), 3)
        # stop the worker thread cleanly
        server.transcribe_queue.put(None)
        worker.join(timeout=2)


# --------------------------------------------------------------------------- #
# Task 3 — HTTP integration (spawn the real server on a test port)
# --------------------------------------------------------------------------- #


def _encode_multipart(fields, file_field=None):
    """Build a minimal multipart/form-data body. Returns (content_type, body bytes)."""
    boundary = "----testboundary1234567890"
    lines = []
    for name, value in fields.items():
        lines.append(f"--{boundary}".encode())
        lines.append(f'Content-Disposition: form-data; name="{name}"'.encode())
        lines.append(b"")
        lines.append(str(value).encode())
    if file_field is not None:
        name, filename, data = file_field[0], file_field[1], file_field[2]
        file_ct = file_field[3] if len(file_field) > 3 else "audio/webm"
        if isinstance(data, str):
            data = data.encode()
        lines.append(f"--{boundary}".encode())
        lines.append(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"'.encode()
        )
        lines.append(f"Content-Type: {file_ct}".encode())
        lines.append(b"")
        lines.append(data)
    lines.append(f"--{boundary}--".encode())
    lines.append(b"")
    body = b"\r\n".join(lines)
    return f"multipart/form-data; boundary={boundary}", body


class TestHttpIntegration(unittest.TestCase):
    PORT = 7079

    @classmethod
    def setUpClass(cls):
        cls.outdir = tempfile.TemporaryDirectory()
        env = dict(os.environ)
        env["PORT"] = str(cls.PORT)
        env["OUT_BASE"] = cls.outdir.name
        # A stub transcribe.sh that just writes the expected outputs.
        stub = pathlib.Path(cls.outdir.name) / "stub_transcribe.sh"
        stub.write_text(
            "#!/usr/bin/env bash\n"
            'dir="$(dirname "$1")"\n'
            'printf "# Notes\\n" > "$dir/notes.md"\n'
            'printf "text\\n" > "$dir/transcript.txt"\n'
            'printf "1\\n" > "$dir/transcript.srt"\n'
        )
        stub.chmod(0o755)
        env["TRANSCRIBE_SH"] = str(stub)
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "server.py")], env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        # Wait for the port to accept connections.
        for _ in range(40):
            try:
                c = http.client.HTTPConnection("127.0.0.1", cls.PORT, timeout=1)
                c.request("GET", "/")
                c.getresponse().read()
                c.close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("server did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=5)
        cls.outdir.cleanup()

    def _conn(self):
        return http.client.HTTPConnection("127.0.0.1", self.PORT, timeout=5)

    def test_get_index(self):
        c = self._conn()
        c.request("GET", "/")
        resp = c.getresponse()
        body = resp.read().decode("utf-8", "replace")
        self.assertEqual(resp.status, 200)
        self.assertIn("text/html", resp.getheader("Content-Type"))
        self.assertIn("getDisplayMedia", body)
        c.close()

    def test_transcribe_and_status_flow(self):
        ct, body = _encode_multipart(
            {"title": "Test Lecture", "lang": "auto", "model": "large-v3-turbo"},
            file_field=("audio", "recording.webm", b"x" * 4096),
        )
        c = self._conn()
        c.request("POST", "/api/transcribe", body=body, headers={"Content-Type": ct})
        resp = c.getresponse()
        data = resp.read().decode()
        self.assertEqual(resp.status, 200, data)
        import json
        sid = json.loads(data)["session_id"]
        c.close()

        # Poll status until done (stub is fast).
        final = None
        for _ in range(50):
            c = self._conn()
            c.request("GET", f"/api/status/{sid}")
            r = c.getresponse()
            final = json.loads(r.read().decode())
            c.close()
            if final["status"] in ("done", "failed"):
                break
            time.sleep(0.1)
        self.assertEqual(final["status"], "done", final)
        self.assertIn("Notes", final["notes"])
        # Audio deleted, text kept.
        folder = pathlib.Path(final["folder"])
        self.assertFalse((folder / "recording.webm").exists())
        self.assertTrue((folder / "notes.md").exists())

    def test_status_unknown_404(self):
        c = self._conn()
        c.request("GET", "/api/status/does-not-exist")
        self.assertEqual(c.getresponse().status, 404)
        c.close()

    def test_missing_audio_400(self):
        ct, body = _encode_multipart({"title": "x"}, file_field=None)
        c = self._conn()
        c.request("POST", "/api/transcribe", body=body, headers={"Content-Type": ct})
        self.assertEqual(c.getresponse().status, 400)
        c.close()

    def test_tiny_audio_400(self):
        ct, body = _encode_multipart(
            {"title": "x"}, file_field=("audio", "r.webm", b"tiny")
        )
        c = self._conn()
        c.request("POST", "/api/transcribe", body=body, headers={"Content-Type": ct})
        self.assertEqual(c.getresponse().status, 400)
        c.close()

    def test_upload_transcript_file_then_pending(self):
        text = "This is a stored transcript. " * 5
        ct, body = _encode_multipart(
            {"title": "Backend Intro"},
            file_field=("transcript", "tactiq-free-transcript-xyz.txt", text, "text/plain"),
        )
        c = self._conn()
        c.request("POST", "/api/upload-transcript", body=body, headers={"Content-Type": ct})
        r = c.getresponse()
        data = json.loads(r.read().decode())
        c.close()
        self.assertEqual(r.status, 200, data)
        self.assertEqual(data["status"], "pending")
        folder = pathlib.Path(data["folder"])
        self.assertTrue((folder / "transcript.txt").exists())
        self.assertTrue((folder / "meta.json").exists())

        # It now shows up in /api/pending.
        c = self._conn()
        c.request("GET", "/api/pending")
        r = c.getresponse()
        pend = json.loads(r.read().decode())
        c.close()
        titles = [p["title"] for p in pend["pending"]]
        self.assertIn("Backend Intro", titles)

    def test_upload_transcript_pasted_text(self):
        ct, body = _encode_multipart(
            {"title": "", "text": "pasted transcript body that is long enough"},
            file_field=None,
        )
        c = self._conn()
        c.request("POST", "/api/upload-transcript", body=body, headers={"Content-Type": ct})
        r = c.getresponse()
        data = json.loads(r.read().decode())
        c.close()
        self.assertEqual(r.status, 200, data)
        self.assertEqual(data["title"], "Transcript")  # default when none given

    def test_upload_transcript_empty_400(self):
        ct, body = _encode_multipart({"title": "x", "text": "  "}, file_field=None)
        c = self._conn()
        c.request("POST", "/api/upload-transcript", body=body, headers={"Content-Type": ct})
        self.assertEqual(c.getresponse().status, 400)
        c.close()

    def test_upload_transcript_missing_400(self):
        ct, body = _encode_multipart({"title": "x"}, file_field=None)
        c = self._conn()
        c.request("POST", "/api/upload-transcript", body=body, headers={"Content-Type": ct})
        self.assertEqual(c.getresponse().status, 400)
        c.close()


if __name__ == "__main__":
    unittest.main()
