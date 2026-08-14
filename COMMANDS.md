# Commands — Lecture Tab Transcriber (macOS · Chrome)

Quick copy-paste reference. Run in **Terminal**.

> Always start from the project folder:
> ```bash
> cd ~/lecture-tab-transcriber
> ```

---

## 1. Start the tool (the everyday command)

```bash
./run.command
```

Starts the local server and opens Chrome at `http://127.0.0.1:7070`.
Press **Ctrl-C** in the terminal to stop. (You can also double-click `run.command` in Finder.)

Then in the browser: **➕ Add tab → Start** → pick the tab, **tick "Share tab audio"** →
**Stop** → **Transcribe**.

---

## 2. Options (environment variables)

```bash
# Use a different port
PORT=8080 ./run.command

# Point at a different transcribe.sh (default is the sibling lecture-transcriber)
TRANSCRIBE_SH=/path/to/bin/transcribe.sh ./run.command

# Change where transcripts are saved
OUT_BASE="$HOME/Desktop/TabTranscripts" ./run.command
```

---

## 2b. Already have a transcript? (upload → store → notes later)

You don't have to record. On the page, use **"📄 Already have a transcript?"**:
choose a `.txt` (or paste text) → **Upload & store**. It's saved as *pending* (not
transcribed) and shows under **🕒 Pending notes**.

Then generate the detailed notes from the terminal:

```bash
# See what's waiting (uses OUT_BASE, default ~/LectureTranscripts)
./bin/list-pending.sh
```

Then, in your AI assistant, say: **"process the pending transcripts"**. It reads each
pending folder's `transcript.txt` and writes the detailed notes there.

---

## 3. Where results go

```
~/Documents/LectureTabTranscripts/<date>_<title>/
    notes.md          <- timestamped, best for studying
    transcript.txt    <- plain text
    transcript.srt    <- subtitles
    (audio is auto-deleted after a successful transcription)
```

---

## 4. Run the tests

```bash
python3 -m unittest discover -s tests -v
```

---

## 5. Cleanup (delete any leftover audio, keep transcripts)

```bash
find ~/Documents/LectureTabTranscripts -type f \( -name '*.webm' -o -name '*.wav' \) -delete
```

(Leftover audio only happens when a transcription failed — successful ones self-clean.)

---

## Troubleshooting

```bash
# "transcribe.sh not found": set up the sibling tool first, or point TRANSCRIBE_SH at it.
ls -l ~/lecture-transcriber/bin/transcribe.sh

# Port already in use? pick another:
PORT=7071 ./run.command
```

- **No audio in the transcript?** In Chrome's picker you must tick **"Share tab audio"**
  (bottom-left) before clicking Share. Also keep the video player's own volume up — but
  don't use the tab's mute button (that silences the capture).
- **Wrong browser?** Use **Chrome or Edge**. Safari/Firefox can't isolate tab audio.
