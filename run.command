#!/usr/bin/env bash
# Double-click this file in Finder (or run it in Terminal) to start the
# Lecture Tab Transcriber. It launches the local server and opens Chrome.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-7070}"
URL="http://127.0.0.1:${PORT}"
TRANSCRIBE_SH="${TRANSCRIBE_SH:-$(cd .. && pwd)/lecture-transcriber/bin/transcribe.sh}"

if [ ! -x "$TRANSCRIBE_SH" ]; then
  echo "ERROR: transcribe.sh not found or not executable at:"
  echo "  $TRANSCRIBE_SH"
  echo
  echo "This tool reuses the macOS 'lecture-transcriber' Whisper pipeline."
  echo "Set it up first, or set TRANSCRIBE_SH to point at its bin/transcribe.sh."
  exit 1
fi
export TRANSCRIBE_SH PORT

echo "Starting Lecture Tab Transcriber on $URL …"
python3 server.py &
SERVER_PID=$!

trap 'kill $SERVER_PID 2>/dev/null || true; exit 0' INT TERM

# Wait (up to ~5s) for the port to start listening, then open the browser.
for _ in $(seq 1 20); do
  if nc -z 127.0.0.1 "$PORT" 2>/dev/null; then break; fi
  sleep 0.25
done

# Prefer Chrome explicitly (per-tab audio needs Chromium); fall back to default.
open -a "Google Chrome" "$URL" 2>/dev/null || open "$URL"

echo "Server running (PID $SERVER_PID). Press Ctrl-C here to stop."
wait $SERVER_PID
