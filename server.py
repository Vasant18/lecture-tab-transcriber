#!/usr/bin/env python3
"""Local backend for the Lecture Tab Transcriber.

Receives per-tab audio recordings from the browser (index.html), runs them
through the existing macOS `transcribe.sh` pipeline (whisper.cpp), and deletes
the audio once the text outputs exist. Pure Python 3.9 stdlib — no pip installs.

Endpoints:
  GET  /                     -> index.html
  GET  /index.html           -> index.html
  POST /api/transcribe       -> multipart {audio, title, lang, model} -> {session_id}
  GET  /api/status/<id>      -> {status, ...}  (queued|transcribing|done|failed)
  POST /api/upload-transcript-> multipart {transcript(file) OR text, title} -> {folder}
                               (stores an existing .txt for later note generation)
  GET  /api/pending          -> {pending: [{folder, title, created, chars, ...}]}

Config via env vars (all optional):
  PORT           default 7070
  TRANSCRIBE_SH  default <sibling lecture-transcriber>/bin/transcribe.sh
  OUT_BASE       default ~/LectureTranscripts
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
    str(HERE.parent / "lecture-transcriber" / "bin" / "transcribe.sh"),
)

OUT_BASE = pathlib.Path(
    os.environ.get("OUT_BASE", os.path.expanduser("~/LectureTranscripts"))
)

MAX_BYTES = 500 * 1024 * 1024  # reject uploads larger than 500 MB
MIN_BYTES = 1024               # reject blobs smaller than 1 KB (empty recording)

MAX_TRANSCRIPT_BYTES = 20 * 1024 * 1024  # reject text transcripts larger than 20 MB
MIN_TRANSCRIPT_BYTES = 20                # reject essentially-empty transcripts

# --------------------------------------------------------------------------- #
# Pure functions (importable, unit-tested in tests/test_server_units.py)
# --------------------------------------------------------------------------- #


class MultipartField:
    """One parsed multipart/form-data part (cgi.FieldStorage replacement)."""

    __slots__ = ("name", "filename", "raw")

    def __init__(self, name, filename, raw):
        self.name = name
        self.filename = filename
        self.raw = raw

    @property
    def value(self):
        """Best-effort text value of the field."""
        return self.raw.decode("utf-8", "replace")


def parse_multipart(content_type, body):
    """Parse a multipart/form-data body into {name: MultipartField}.

    Pure-stdlib replacement for cgi.FieldStorage, which was removed in
    Python 3.13. Handles the simple flat forms this server uses (a few text
    fields plus at most one file part). Returns {} if the boundary is missing.
    """
    fields = {}
    marker = "boundary="
    idx = content_type.find(marker)
    if idx == -1:
        return fields
    boundary = content_type[idx + len(marker):].strip().strip('"')
    if not boundary:
        return fields

    delim = b"--" + boundary.encode()
    for segment in body.split(delim):
        seg = segment.strip(b"\r\n")
        if not seg or seg == b"--":
            continue
        head, sep, content = seg.partition(b"\r\n\r\n")
        if not sep:
            continue
        headers = head.decode("utf-8", "replace")
        disp = ""
        for line in headers.split("\r\n"):
            if line.lower().startswith("content-disposition:"):
                disp = line
                break
        if "form-data" not in disp:
            continue
        name = _mp_param(disp, "name")
        if name is None:
            continue
        filename = _mp_param(disp, "filename")
        fields[name] = MultipartField(name, filename, content)
    return fields


def _mp_param(disposition, key):
    """Pull a quoted parameter (name=, filename=) out of a header line."""
    token = key + '="'
    start = disposition.find(token)
    if start == -1:
        return None
    start += len(token)
    end = disposition.find('"', start)
    if end == -1:
        return None
    return disposition[start:end]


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


def write_transcript_session(title, text, base_dir, source_filename=None):
    """Store an already-existing transcript for later note generation.

    Creates a session folder, writes ``transcript.txt`` and a ``meta.json``
    marking it ``status: "pending"`` so the notes step (run separately, in the
    terminal) can find it. Returns the folder path.
    """
    session_dir = make_session_folder(title, base_dir)
    (session_dir / "transcript.txt").write_text(text, encoding="utf-8")
    meta = {
        "kind": "uploaded_transcript",
        "title": title or "Lecture",
        "status": "pending",            # pending -> notes_done
        "created": datetime.now().isoformat(timespec="seconds"),
        "source_filename": source_filename,
        "chars": len(text),
        "notes_file": None,             # set when notes are generated
    }
    (session_dir / "meta.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )
    return session_dir


def read_meta(session_dir):
    """Return the parsed meta.json for a session, or None if absent/invalid."""
    p = pathlib.Path(session_dir) / "meta.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def list_pending(base_dir):
    """List stored transcripts still awaiting note generation.

    Scans immediate subfolders of ``base_dir`` for a ``meta.json`` whose
    ``status`` is ``"pending"`` and a ``transcript.txt`` beside it. Returns a
    list of dicts sorted newest-first.
    """
    base_dir = pathlib.Path(base_dir)
    out = []
    if not base_dir.exists():
        return out
    for child in base_dir.iterdir():
        if not child.is_dir():
            continue
        meta = read_meta(child)
        if not meta or meta.get("status") != "pending":
            continue
        if not (child / "transcript.txt").exists():
            continue
        out.append({
            "folder": str(child),
            "title": meta.get("title", child.name),
            "created": meta.get("created", ""),
            "chars": meta.get("chars", 0),
            "source_filename": meta.get("source_filename"),
        })
    out.sort(key=lambda d: d["created"], reverse=True)
    return out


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
        if self.path == "/api/pending":
            self._handle_pending()
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/transcribe":
            self._handle_transcribe()
            return
        if self.path == "/api/upload-transcript":
            self._handle_upload_transcript()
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

    def _read_multipart(self, max_bytes):
        """Validate + read a multipart body. Returns (fields, error_tuple).

        On any problem returns (None, (code, message)); the caller sends it.
        """
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            return None, (400, "expected multipart/form-data")
        try:
            content_length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            content_length = 0
        if content_length > max_bytes:
            return None, (413, f"too large (>{max_bytes // 1024 // 1024}MB)")
        body = self.rfile.read(content_length) if content_length else b""
        return parse_multipart(content_type, body), None

    def _handle_transcribe(self):
        fields, err = self._read_multipart(MAX_BYTES)
        if err is not None:
            self._send_json(err[0] if err[0] != 400 else 400, {"error": err[1]})
            return

        title = fields["title"].value if "title" in fields else "Lecture"
        lang = fields["lang"].value if "lang" in fields else "auto"
        model = fields["model"].value if "model" in fields else "large-v3-turbo"

        audio_item = fields.get("audio")
        if audio_item is None:
            self._send_json(400, {"error": "missing audio field"})
            return

        audio_bytes = audio_item.raw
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

    def _handle_pending(self):
        self._send_json(200, {"pending": list_pending(OUT_BASE)})

    def _handle_upload_transcript(self):
        """Store an already-downloaded transcript (.txt) for later notes.

        Accepts either a file field ``transcript`` or a plain ``text`` field,
        plus an optional ``title``. Nothing is transcribed here — the file is
        parked with status "pending" for the separate note-generation step.
        """
        fields, err = self._read_multipart(MAX_TRANSCRIPT_BYTES)
        if err is not None:
            code = err[0]
            msg = "transcript " + err[1] if code == 413 else err[1]
            self._send_json(code, {"error": msg})
            return

        title = (fields["title"].value if "title" in fields else "").strip()
        source_filename = None
        text = None

        # Prefer an uploaded file; fall back to a pasted "text" field.
        transcript_item = fields.get("transcript")
        if transcript_item is not None and transcript_item.filename is not None:
            source_filename = transcript_item.filename
            text = transcript_item.value
        elif "text" in fields:
            text = fields["text"].value

        if text is None:
            self._send_json(400, {"error": "provide a 'transcript' file or a 'text' field"})
            return

        text = text.strip()
        if len(text.encode("utf-8")) < MIN_TRANSCRIPT_BYTES:
            self._send_json(400, {"error": "transcript is empty or too short"})
            return

        # Default the title from the source filename when none was given.
        if not title:
            if source_filename:
                title = pathlib.Path(source_filename).stem
            else:
                title = "Transcript"

        session_dir = write_transcript_session(
            title, text, OUT_BASE, source_filename=source_filename
        )
        self._send_json(200, {
            "folder": str(session_dir),
            "title": title,
            "chars": len(text),
            "status": "pending",
        })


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
