#!/bin/zsh
# Builds fnspeak.app into ~/Applications and starts it.
#
#   ./scripts/build-app.sh            install or update
#   ./scripts/build-app.sh --smart    also install smart cleanup mode (a local LLM, 11 more packages)
#   ./scripts/build-app.sh --whisper  also install the Whisper speech engine
#
# Optional parts that are already installed are kept on later runs, so the flags are only needed once.
#
# The app is a small launcher that runs this repo's Python code, so macOS permissions (Microphone, Input Monitoring,
# Accessibility) belong to "fnspeak" instead of Terminal. Run this once, and again after a git pull.
#
# macOS ties the permissions to the app's exact build, and two compiles never produce the same bytes. So the app is
# only rebuilt when its inputs change (the launcher source, icon, Info.plist or compiler). Python changes don't count:
# the app runs the code from this repo, so a pull that only touches dictation/ keeps the permissions.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP_DIR="$HOME/Applications"
APP="$APP_DIR/fnspeak.app"
BUNDLE_ID="io.github.nuno-gouveia.fnspeak"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"

# `uv sync` removes anything it wasn't asked for, so ask again for the optional parts already installed.
has_package() { local found=("$REPO"/.venv/lib/python*/site-packages/$1(N)); (( ${#found} )); }
typeset -aU EXTRAS=()
for arg in "$@"; do
  case "$arg" in
    --smart) EXTRAS+=(smart) ;;
    --whisper) EXTRAS+=(whisper) ;;
    *) echo "Unknown option $arg. Use --smart and/or --whisper." >&2; exit 2 ;;
  esac
done
has_package mlx_lm && EXTRAS+=(smart)
has_package mlx_whisper && EXTRAS+=(whisper)
SYNC_ARGS=()
for extra in $EXTRAS; do SYNC_ARGS+=(--extra "$extra"); done

echo "Installing Python dependencies${EXTRAS:+ (with ${(j:, :)EXTRAS})}..."
(cd "$REPO" && "$UV" sync --quiet $SYNC_ARGS)

if [[ ! -f "$REPO/macos/AppIcon.icns" ]]; then
  ICONS="$(mktemp -d)"
  swift "$REPO/macos/make-icon.swift" "$ICONS/icon.png"
  mkdir "$ICONS/AppIcon.iconset"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$ICONS/icon.png" --out "$ICONS/AppIcon.iconset/icon_${s}x${s}.png" >/dev/null
    sips -z $((s * 2)) $((s * 2)) "$ICONS/icon.png" --out "$ICONS/AppIcon.iconset/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONS/AppIcon.iconset" -o "$REPO/macos/AppIcon.icns"
fi
PLIST_XML="$(cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>fnspeak</string>
  <key>CFBundleDisplayName</key><string>fnspeak</string>
  <key>CFBundleIdentifier</key><string>$BUNDLE_ID</string>
  <key>CFBundleExecutable</key><string>fnspeak</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>fnspeak records while you hold Fn and transcribes it on this Mac.</string>
  <key>FNSpeakRepo</key><string>$REPO</string>
</dict>
</plist>
PLIST
)"

BUILD_HASH="$({ cat "$REPO/macos/Launcher.swift" "$REPO/macos/AppIcon.icns"; echo "$PLIST_XML"; swiftc --version 2>&1; } | shasum -a 256 | cut -d' ' -f1)"
INSTALLED_HASH="$(cat "$APP/Contents/Resources/build-hash" 2>/dev/null || true)"

running() { pgrep -x fnspeak >/dev/null; }

if [[ "$BUILD_HASH" == "$INSTALLED_HASH" ]]; then
  echo "fnspeak.app is unchanged, keeping the installed copy (and its permissions)."
else
  STAGE="$(mktemp -d)/fnspeak.app"
  mkdir -p "$STAGE/Contents/MacOS" "$STAGE/Contents/Resources"
  echo "Compiling the launcher..."
  swiftc -O -o "$STAGE/Contents/MacOS/fnspeak" "$REPO/macos/Launcher.swift"
  cp "$REPO/macos/AppIcon.icns" "$STAGE/Contents/Resources/AppIcon.icns"
  echo "$PLIST_XML" > "$STAGE/Contents/Info.plist"
  echo "$BUILD_HASH" > "$STAGE/Contents/Resources/build-hash"
  codesign --force --sign - --identifier "$BUNDLE_ID" "$STAGE"

  if running; then
    echo "Quitting the running fnspeak..."
    osascript -e "quit app id \"$BUNDLE_ID\"" >/dev/null 2>&1 || pkill -x fnspeak || true
    for _ in {1..30}; do running || break; sleep 0.2; done
  fi
  mkdir -p "$APP_DIR"
  rm -rf "$APP"
  mv "$STAGE" "$APP"
  echo "Installed $APP"
  echo "This is a new build, so macOS may ask for Microphone, Input Monitoring and Accessibility again."
fi

# Opening fnspeak while it runs restarts the dictation, so updated Python code takes effect.
if running; then
  open "$APP"
  echo "fnspeak restarted. Wait for 🎙 in the menu bar, then hold Fn."
else
  open "$APP"
  echo "fnspeak started. Wait for 🎙 in the menu bar, then hold Fn."
fi
