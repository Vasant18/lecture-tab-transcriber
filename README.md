# Lecture Tab Transcriber (macOS · Chrome)

Capture the audio of **one specific browser tab at a time** — no mixing with other
tabs or system sounds — and transcribe each into study notes, fully locally.

This is the per-tab sibling of `lecture-transcriber`. That tool records *all* system
audio into one file (great for a single lecture). This one uses Chrome's built-in
**per-tab audio capture**, so you can run several videos at once and get a **separate,
clean transcript for each** — perfect for batch-transcribing multiple lectures.

> **Browser:** Google Chrome or Microsoft Edge only. Per-tab audio isolation is a
> Chromium feature — Safari and Firefox can't do it.

## What it does
1. You open a small local web page and add a **row per video**.
2. Each row's **Start** opens Chrome's share picker → you pick a tab and tick
   **"Share tab audio"**. Only that tab's audio is captured.
3. **Stop**, then **Transcribe** → Whisper runs on your Mac (reusing the
   `lecture-transcriber` pipeline) → you get `notes.md`, `transcript.txt`, `transcript.srt`.
4. The audio files are **deleted automatically** once the text exists.

Nothing is uploaded — the web page talks only to a local server on `127.0.0.1`.

## Requirements
- macOS on Apple Silicon (uses whisper.cpp via Metal).
- The **`lecture-transcriber`** tool set up alongside this one (provides `transcribe.sh`,
  `whisper-cli`, `ffmpeg`, and the downloaded model). No extra Python packages needed —
  this backend is pure Python 3.9 stdlib.
- Google Chrome (or Edge).

## Run
```bash
cd ~/lecture-tab-transcriber
./run.command
```
(Or double-click `run.command` in Finder.) It starts the local server and opens Chrome at
`http://127.0.0.1:7070`. Press **Ctrl-C** in the terminal to stop.

## Use
1. Click **➕ Add tab**, give the row a title.
2. Click **Start** → in Chrome's picker choose the tab playing your lecture and
   **tick "Share tab audio"** (bottom-left) → Share.
3. Watch normally. Add more rows for more tabs — they record independently.
4. Click **Stop**, then **Transcribe**. Watch the status go
   Uploading → Queued → Transcribing → Done.
5. Results appear in the row and are saved to
   `~/Documents/LectureTabTranscripts/<date>_<title>/`.

Transcriptions run **one at a time** (a queue), so if you transcribe several at once the
later ones show a queue position. Recording many tabs simultaneously is fine.

## Already have a transcript? (upload → store → generate notes later)

If you already downloaded a transcript (e.g. a tactiq `.txt`), you don't need to record
anything. Scroll to **"📄 Already have a transcript?"** on the page:

1. Optionally set a **title** (defaults to the file name).
2. **Choose a `.txt` file** (or paste the text into the box).
3. Click **Upload & store**. The transcript is **saved, not transcribed** — it lands in a
   session folder marked `status: "pending"` (see `meta.json`).
4. It appears under **🕒 Pending notes** with its folder path.

Then, to turn stored transcripts into **detailed knowledge-base notes**, do it from the
terminal with your assistant:

> Open your AI assistant in this repo (or the transcript's folder) and say
> **"process the pending transcripts"**. It reads each pending folder's `transcript.txt`
> and builds the full notes.

This split is deliberate: the tool has **no local LLM**, so it stores the raw text and lets
the assistant (which does have one) generate the rich notes on demand. Use the
`bin/list-pending.sh` helper to print the pending folders for the assistant.

## Important notes
- 🔊 Keep the **video player's own volume** up. Your Mac's **system volume can be muted** —
  it doesn't affect the capture. But don't use the **tab's mute button**: that silences
  the captured audio too.
- 👂 You can only really *listen* to one video at a time. The usual workflow is "play
  several, let them transcribe, read the notes after." Capture is independent of volume,
  so you can turn the Mac down and read the transcripts later.
- ❌ On a **transcription failure**, the audio is **kept** (not deleted) and the error is
  shown, so you can diagnose or retry.

## Output
```
<OUT_BASE>/<date>_<title>/
    notes.md          <- timestamped every ~30s, best for studying (recorded audio)
    transcript.txt    <- plain text
    transcript.srt    <- subtitles
    (recording.webm and audio.wav are deleted after success)

<OUT_BASE>/<date>_<title>/          # for an UPLOADED transcript
    transcript.txt    <- the text you uploaded/pasted
    meta.json         <- { status: "pending" | "notes_done", title, ... }
    (detailed notes are added here later by the assistant)
```

## How it works
- **`index.html`** — the recorder UI plus the transcript-upload block. Records tab audio
  with `MediaRecorder` and POSTs it, or uploads an existing `.txt` to store for later.
- **`server.py`** — pure-stdlib local server. Saves the upload, runs the existing
  `transcribe.sh` on it (sequential queue), deletes the audio, returns the text.
  For uploaded transcripts it just parks the text with `meta.json` (`status: pending`).
  Includes a small stdlib multipart parser (`parse_multipart`) since Python 3.13+ removed `cgi`.
- **`bin/list-pending.sh`** — prints pending transcript folders (for the notes step).
- **`run.command`** — starts the server and opens Chrome.

### Endpoints
| Method | Path | Purpose |
|--------|------|---------|
| GET  | `/` | the UI |
| POST | `/api/transcribe` | multipart `{audio,title,lang,model}` → `{session_id}` (record → notes) |
| GET  | `/api/status/<id>` | `{status,...}` for a transcription job |
| POST | `/api/upload-transcript` | multipart `{transcript(file) \| text, title}` → stores as pending |
| GET  | `/api/pending` | `{pending:[…]}` transcripts awaiting note generation |

Config via env vars: `PORT` (default 7070), `TRANSCRIBE_SH` (path to the sibling
pipeline), `OUT_BASE` (default `~/Documents/LectureTabTranscripts`).

## Tests
```bash
python3 -m unittest discover -s tests -v
```
Covers the backend's pure functions, the transcription worker (mocked), and the HTTP
endpoints end-to-end (with a stub transcriber). The browser UI is verified manually.
