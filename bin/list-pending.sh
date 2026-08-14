#!/usr/bin/env bash
# List uploaded transcripts still awaiting note generation.
#
# Scans OUT_BASE (default ~/LectureTranscripts) for session folders whose
# meta.json has status "pending", and prints their folder + title + transcript
# path. Meant to feed the "process the pending transcripts" step.
#
# Usage:
#   ./bin/list-pending.sh
#   OUT_BASE="$HOME/Desktop/TabTranscripts" ./bin/list-pending.sh

set -euo pipefail

OUT_BASE="${OUT_BASE:-$HOME/LectureTranscripts}"

if [[ ! -d "$OUT_BASE" ]]; then
  echo "No output folder at: $OUT_BASE"
  exit 0
fi

found=0
# One meta.json per session folder; only report pending ones.
while IFS= read -r meta; do
  dir="$(dirname "$meta")"
  # Pull status and title without requiring jq (pure grep/sed).
  status="$(sed -n 's/.*"status"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$meta" | head -1)"
  title="$(sed -n 's/.*"title"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$meta" | head -1)"
  [[ "$status" == "pending" ]] || continue
  [[ -f "$dir/transcript.txt" ]] || continue
  found=$((found + 1))
  echo "• ${title:-(untitled)}"
  echo "    folder:     $dir"
  echo "    transcript: $dir/transcript.txt"
done < <(find "$OUT_BASE" -mindepth 2 -maxdepth 2 -name meta.json 2>/dev/null | sort)

if [[ "$found" -eq 0 ]]; then
  echo "Nothing pending in $OUT_BASE"
else
  echo
  echo "$found pending. To generate notes: tell your assistant \"process the pending transcripts\"."
fi
