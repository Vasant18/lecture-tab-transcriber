#!/usr/bin/env python3
"""Local backend for the Lecture Tab Transcriber.

Receives per-tab audio recordings from the browser (index.html), runs them
through the existing macOS `transcribe.sh` pipeline (whisper.cpp), and deletes
the audio once the text outputs exist. Pure Python 3.9 stdlib — no pip installs.

Endpoints:
  GET  /                  -> index.html
  GET  /index.html        -> index.html
  POST /api/transcribe    -> multipart {audio, title, lang, model} -> {session_id}
  GET  /api/status/<id>   -> {status, ...}  (queued|transcribing|done|failed)

Config via env vars (all optional):
  PORT           default 7070
  TRANSCRIBE_SH  default <sibling lecture-transcriber>/bin/transcribe.sh
  OUT_BASE       default ~/Documents/LectureTabTranscripts
"""

import json
import os
import pathlib
import queue
import re
import subprocess
import threading
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

HERE = pathlib.Path(__file__).resolve().parent

PORT = int(os.environ.get("PORT", "7070"))
BIND = "127.0.0.1"

TRANSCRIBE_SH = os.environ.get(
    "TRANSCRIBE_SH",
    "~/lecture-transcriber/bin/transcribe.sh",
)

OUT_BASE = pathlib.Path(
    os.environ.get("OUT_BASE", os.path.expanduser("~/Documents/LectureTabTranscripts"))
)

MAX_BYTES = 500 * 1024 * 1024  # reject uploads larger than 500 MB
MIN_BYTES = 1024               # reject blobs smaller than 1 KB (empty recording)

# --------------------------------------------------------------------------- #
# Pure functions (importable, unit-tested in tests/test_server_units.py)
# --------------------------------------------------------------------------- #


def safe_title(title):
    """Sanitize a user title for use in a folder name."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", (title or "").strip())
    return (cleaned or "Lecture")[:60]


def make_session_folder(title, base_dir):
    """Create and return a new session directory: <stamp>_<safe_title>.

    Retries with a numeric suffix on the rare same-second name collision.
    """
    base_dir = pathlib.Path(base_dir)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    name = f"{stamp}_{safe_title(title)}"
    folder = base_dir / name
    suffix = 1
    while True:
        try:
            folder.mkdir(parents=True, exist_ok=False)
            return folder
        except FileExistsError:
            folder = base_dir / f"{name}_{suffix}"
            suffix += 1


def cleanup_audio(session_dir):
    """Delete the raw recording and intermediate wav; keep text outputs.

    Returns the list of deleted paths (as strings).
    """
    session_dir = pathlib.Path(session_dir)
    deleted = []
    for name in ("recording.webm", "audio.wav"):
        p = session_dir / name
        if p.exists():
            p.unlink()
            deleted.append(str(p))
    return deleted


def collect_results(session_dir):
    """Read the text outputs. Raises FileNotFoundError if incomplete."""
    session_dir = pathlib.Path(session_dir)
    return {
        "notes": (session_dir / "notes.md").read_text(encoding="utf-8"),
        "transcript": (session_dir / "transcript.txt").read_text(encoding="utf-8"),
        "folder": str(session_dir),
    }


def build_transcribe_cmd(audio_path, title, model, lang):
    """Build the argv list for transcribe.sh (list form -> injection-safe)."""
    safe_model = re.sub(r"[^A-Za-z0-9._-]", "", model or "") or "large-v3-turbo"
    safe_lang = re.sub(r"[^A-Za-z0-9_-]", "", lang or "") or "auto"
    return [
        TRANSCRIBE_SH,
        str(audio_path),
        "--model", safe_model,
        "--lang", safe_lang,
        "--title", title or "Lecture",
    ]


# --------------------------------------------------------------------------- #
# Transcription worker (single daemon thread, sequential queue)
# --------------------------------------------------------------------------- #

transcribe_queue = queue.Queue()
sessions = {}
sessions_lock = threading.Lock()


def run_transcription(session_id, session_dir, audio_path, title, model, lang):
    """Run one transcription job. Mutates the sessions dict. Worker-thread only."""
    with sessions_lock:
        if session_id in sessions:
            sessions[session_id]["status"] = "transcribing"

    cmd = build_transcribe_cmd(audio_path, title, model, lang)
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        with sessions_lock:
            if session_id in sessions:
                sessions[session_id]["status"] = "failed"
                sessions[session_id]["error"] = (
                    f"transcribe.sh exited {result.returncode}:\n"
                    + (result.stderr or "")[-2000:]
                )
        # Audio is preserved on failure for diagnosis.
        return

    try:
        data = collect_results(session_dir)
    except FileNotFoundError as exc:
        with sessions_lock:
            if session_id in sessions:
                sessions[session_id]["status"] = "failed"
                sessions[session_id]["error"] = f"Output file missing: {exc}"
        return

    cleanup_audio(session_dir)

    with sessions_lock:
        if session_id in sessions:
            sessions[session_id].update(
                status="done",
                notes=data["notes"],
                transcript=data["transcript"],
                folder=data["folder"],
            )


def _worker():
    while True:
        item = transcribe_queue.get()
        if item is None:
            transcribe_queue.task_done()
            break
        session_id = item[0]
        try:
            run_transcription(*item)
        except Exception as exc:  # never let the worker die
            with sessions_lock:
                if session_id in sessions:
                    sessions[session_id]["status"] = "failed"
                    sessions[session_id]["error"] = str(exc)
        finally:
            transcribe_queue.task_done()


def start_worker():
    t = threading.Thread(target=_worker, name="transcribe-worker", daemon=True)
    t.start()
    return t


# --------------------------------------------------------------------------- #
# HTTP handler
# --------------------------------------------------------------------------- #


class TabTranscribeHandler(BaseHTTPRequestHandler):
    server_version = "LectureTabTranscriber/1.0"

    # -- helpers ---------------------------------------------------------- #

    def _send_json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            body = pathlib.Path(path).read_bytes()
        except FileNotFoundError:
            self._send_json(404, {"error": f"{path} not found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # quieter console
        pass

    # -- routes ----------------------------------------------------------- #

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send_file(HERE / "index.html", "text/html; charset=utf-8")
            return
        if self.path.startswith("/api/status/"):
            self._handle_status(self.path[len("/api/status/"):])
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/transcribe":
            self._handle_transcribe()
            return
        self._send_json(404, {"error": "not found"})

    def _handle_status(self, session_id):
        with sessions_lock:
            s = sessions.get(session_id)
            snapshot = dict(s) if s is not None else None
        if snapshot is None:
            self._send_json(404, {"error": "unknown session"})
            return
        if snapshot.get("status") == "queued":
            pending = list(transcribe_queue.queue)
            position = sum(1 for it in pending if it[0] != session_id) + 1
            snapshot["position"] = position
        snapshot.pop("audio_path", None)  # internal-only
        self._send_json(200, snapshot)

    def _handle_transcribe(self):
        import cgi

        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            self._send_json(400, {"error": "expected multipart/form-data"})
            return

        try:
            content_length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            content_length = 0
        if content_length > MAX_BYTES:
            self._send_json(413, {"error": f"file too large (>{MAX_BYTES // 1024 // 1024}MB)"})
            return

        fs = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={
                "REQUEST_METHOD": "POST",
                "CONTENT_TYPE": content_type,
                "CONTENT_LENGTH": str(content_length),
            },
        )

        title = fs.getvalue("title", "Lecture")
        lang = fs.getvalue("lang", "auto")
        model = fs.getvalue("model", "large-v3-turbo")

        audio_item = fs["audio"] if "audio" in fs else None
        if audio_item is None or getattr(audio_item, "file", None) is None:
            self._send_json(400, {"error": "missing audio field"})
            return

        audio_bytes = audio_item.file.read()
        if len(audio_bytes) < MIN_BYTES:
            self._send_json(400, {"error": "audio blob too small — recording may be empty"})
            return
        if len(audio_bytes) > MAX_BYTES:
            self._send_json(413, {"error": "file too large"})
            return

        session_dir = make_session_folder(title, OUT_BASE)
        audio_path = session_dir / "recording.webm"
        audio_path.write_bytes(audio_bytes)

        session_id = str(uuid.uuid4())
        with sessions_lock:
            sessions[session_id] = {
                "status": "queued",
                "folder": str(session_dir),
                "error": None,
            }
        transcribe_queue.put(
            (session_id, session_dir, audio_path, title, model, lang)
        )
        self._send_json(200, {"session_id": session_id})


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def main():
    if not os.path.exists(TRANSCRIBE_SH):
        print(f"WARNING: transcribe.sh not found at {TRANSCRIBE_SH}")
        print("Set TRANSCRIBE_SH env var to override. Transcription will fail until fixed.")
    OUT_BASE.mkdir(parents=True, exist_ok=True)
    start_worker()
    httpd = ThreadingHTTPServer((BIND, PORT), TabTranscribeHandler)
    print(f"Lecture Tab Transcriber running at http://{BIND}:{PORT}")
    print(f"Output folder: {OUT_BASE}")
    print("Press Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        httpd.shutdown()


if __name__ == "__main__":
    main()
