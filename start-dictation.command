#!/bin/zsh
# Runs fnspeak without the app, for development. Normally you open fnspeak.app instead (see the README).
# Double-click to start dictation in the background (menu bar 🎙). Quit it from the menu bar icon.
# Runs through Terminal so macOS permissions (Microphone, Input Monitoring, Accessibility) attach to Terminal.
cd "$(dirname "$0")"
mkdir -p logs
# Match only the Python process itself, not an editor or shell that mentions dictation/app.py.
if pgrep -f '(^|/)python[0-9.]* (-u )?-m dictation\.app$' >/dev/null; then
  echo "Dictation is already running (🎙 in the menu bar)."
else
  UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
  nohup "$UV" run python -u -m dictation.app >> logs/dictation.log 2>&1 &
  echo "Dictation started. Log: $(pwd)/logs/dictation.log"
fi
sleep 1
osascript -e 'tell application "Terminal" to close (every window whose name contains "start-dictation")' >/dev/null 2>&1 &
exit 0
