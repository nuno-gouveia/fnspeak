#!/bin/zsh
# Puts what's needed to analyse a crash into one zip on your Desktop:
# - logs/dictation.log (your dictated text isn't in it, unless you turned on LOG_TEXT in config.py)
# - macOS crash reports for fnspeak and its Python process from the last 14 days
# - your settings.json and the fnspeak version
# Your history/ folder is never included. Crash reports contain file paths, which include your Mac username.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
STAMP="$(date +%Y-%m-%d_%H%M)"
WORK="$(mktemp -d)/fnspeak-logs-$STAMP"
OUT="$HOME/Desktop/fnspeak-logs-$STAMP.zip"
mkdir -p "$WORK/crash-reports"

[[ -f "$REPO/logs/dictation.log" ]] && cp "$REPO/logs/dictation.log" "$WORK/"
[[ -f "$REPO/settings.json" ]] && cp "$REPO/settings.json" "$WORK/"

# Native crashes (segfaults, aborts) and memory kills are reported by macOS, not by fnspeak.
for dir in "$HOME/Library/Logs/DiagnosticReports" "$HOME/Library/Logs/DiagnosticReports/Retired"; do
  [[ -d "$dir" ]] || continue
  find "$dir" -maxdepth 1 -type f -mtime -14 \( -iname 'python*' -o -iname 'fnspeak*' \) -exec cp {} "$WORK/crash-reports/" \;
done

{
  echo "fnspeak commit: $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "macOS: $(sw_vers -productVersion 2>/dev/null) ($(uname -m))"
  echo "Collected: $(date)"
} > "$WORK/about.txt"

(cd "$(dirname "$WORK")" && zip -qr "$OUT" "$(basename "$WORK")")
REPORTS=("$WORK"/crash-reports/*(N))
echo "Saved $OUT"
echo "It has the log and ${#REPORTS} macOS crash report(s). Share it to get the crash analysed."
