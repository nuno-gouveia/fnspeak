"""Menu bar app: hold the dictation key (Fn by default) to dictate, release to paste at the cursor.

Menu bar icon: 🎙 ready · 🔴 listening · ⏳ transcribing · ⚠️ last paste may have failed (text is in history).
The floating island at the bottom of the screen shows the same states while you work.

If the microphone hangs while stopping (a CoreAudio deadlock when the input device changes mid-recording), fnspeak
transcribes what it already heard, or says the recording was lost, and restarts itself to get the microphone back.
"""

import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import AppKit
import rumps
from Foundation import NSActivityLatencyCritical, NSActivityUserInitiatedAllowingIdleSystemSleep, NSProcessInfo
from PyObjCTools import AppHelper

from . import cleanup, config, history, paster, settings, transcriber
from .hotkey import DEFAULT_KEY, KEYS, HotkeyWatcher
from .overlay import Island
from .recorder import MicFrozen, Recorder

ICON_READY, ICON_REC, ICON_BUSY, ICON_LOADING = "🎙", "🔴", "⏳", "💤"

# fnspeak.app runs this process and restarts it when it exits with this code (see macos/Launcher.swift).
RESTART_EXIT_CODE = 75

# A message for the next process to show once it is ready, written just before a restart. Lives in logs/ (git-ignored).
NOTICE_FILE = Path(__file__).resolve().parent.parent / "logs" / "pending-notice.txt"

# How long the "restarting" message stays on screen before the process restarts.
RESTART_DELAY_SECONDS = 3.0


def _sound(name: str) -> None:
    if config.SOUNDS:
        sound = AppKit.NSSound.soundNamed_(name)
        if sound:
            sound.play()


class DictationApp(rumps.App):
    def __init__(self) -> None:
        super().__init__("Dictation", title=ICON_LOADING, quit_button=None)
        self._mode_items = {
            "off": rumps.MenuItem("Off (exact words)", callback=lambda _: self.set_mode("off")),
            "light": rumps.MenuItem("Light (drop um, repeats; instant)", callback=lambda _: self.set_mode("light")),
            "smart": rumps.MenuItem("Smart (local LLM, +2-5s)", callback=lambda _: self.set_mode("smart")),
        }
        self._key_items = {
            key_id: rumps.MenuItem(key.label, callback=lambda _, k=key_id: self.set_hotkey(k))
            for key_id, key in KEYS.items()
        }
        self.menu = [
            (
                "Settings",
                [
                    ("Dictation key", list(self._key_items.values())),
                    ("Cleanup", list(self._mode_items.values())),
                ],
            ),
            None,
            rumps.MenuItem("Copy last transcription", callback=self.copy_last),
            rumps.MenuItem("Copy last raw transcription", callback=self.copy_last_raw),
            rumps.MenuItem("Open today's history", callback=self.open_history),
            None,
            rumps.MenuItem("Restart", callback=self.restart),
            rumps.MenuItem("Quit", callback=lambda _: rumps.quit_application()),
        ]
        for name, item in self._mode_items.items():
            item.state = name == config.CLEANUP_MODE
        for key_id, item in self._key_items.items():
            item.state = key_id == config.HOTKEY
        self._recorder = Recorder()
        self._jobs: queue.Queue = queue.Queue()
        self._recording = False
        self._pressed_at = 0.0
        self._ready = False
        self._last_text = ""
        self._last_raw = ""
        self._island = Island(level_source=lambda: self._recorder.level)
        # Stop App Nap from throttling this background process while it waits for the dictation key.
        self._activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            NSActivityUserInitiatedAllowingIdleSystemSleep | NSActivityLatencyCritical, "Push-to-talk dictation"
        )

        self._watcher = HotkeyWatcher(self._on_press, self._on_release, self._on_combo, config.HOTKEY)
        self._watcher.start()
        threading.Thread(target=self._worker, daemon=True).start()

    # ---- Dictation key events (main thread) ----
    def _on_press(self) -> None:
        if not self._ready or self._recording:
            return
        try:
            self._recorder.start()
        except Exception as exc:  # noqa: BLE001 - mic missing or permission denied; keep the app alive
            print(f"Could not start the microphone: {exc}")
            self._island.error("Microphone unavailable")
            return
        self._recording = True
        self._pressed_at = time.monotonic()
        self.title = ICON_REC
        self._island.listening()
        # Warm the models while you speak, so a cold start after idle overlaps with talking, not waiting.
        self._jobs.put(("nudge",))
        _sound("Tink")

    def _on_release(self) -> None:
        if not self._recording:
            return
        self._recording = False
        held = time.monotonic() - self._pressed_at
        try:
            audio = self._recorder.stop()
        except MicFrozen as exc:
            self._mic_frozen(exc.audio if held >= config.MIN_HOLD_SECONDS else None)
            return
        if held < config.MIN_HOLD_SECONDS:
            self.title = ICON_READY
            self._island.hide()
            return
        _sound("Pop")
        self.title = ICON_BUSY
        self._island.busy("Transcribing")
        self._jobs.put(("clip", audio, paster.frontmost_app_name()))

    def _on_combo(self) -> None:
        self._cancel_recording()

    def _cancel_recording(self) -> None:
        if self._recording:
            self._recording = False
            try:
                self._recorder.stop()
            except MicFrozen:
                self._mic_frozen(None)
                return
            self.title = ICON_READY
            self._island.hide()

    def _mic_frozen(self, audio) -> None:
        """The microphone hung while stopping. Keep what was heard if there is any, tell the user, then restart.

        `audio` is None for a tap or a cancelled recording, where nothing was meant to be transcribed.
        """
        self._ready = False  # ignore the dictation key until the restart
        print("Microphone stopped responding (CoreAudio hang, often a mic or headset change). Restarting.")
        if audio is not None and len(audio) / config.SAMPLE_RATE >= config.MIN_HOLD_SECONDS:
            # Transcribe and paste it as usual; the worker restarts after that.
            self.title = ICON_BUSY
            self._island.busy("Mic froze, saving what you said")
            self._jobs.put(("clip", audio, paster.frontmost_app_name()))
            self._jobs.put(("restart",))
            return
        if audio is not None:
            print("The last recording was lost: no audio was captured before the hang.")
            _write_notice("Last recording lost (mic froze)")
            self._island.error("Mic froze, last recording lost")
        else:
            self._island.error("Mic froze, restarting")
        self.title = "⚠️"
        threading.Timer(RESTART_DELAY_SECONDS, self._ui, args=(self._restart,)).start()

    # ---- Background transcription ----
    def _ui(self, fn, *args) -> None:
        AppHelper.callAfter(fn, *args)

    def _finish(self, icon: str, island_call, *args) -> None:
        self._ui(setattr, self, "title", icon)
        self._ui(island_call, *args)

    def _worker(self) -> None:
        transcriber.keep_in_memory()
        print(f"Loading {config.ENGINE} model (first run downloads it, ~1-2 GB)...")
        transcriber.warm_up()
        if config.CLEANUP_MODE == "smart":
            self._load_smart()
        self._ready = True
        self._ui(setattr, self, "title", ICON_READY)
        print(f"Ready. Hold {KEYS[config.HOTKEY].label} to dictate.")
        notice = _take_notice()
        if notice:
            self._ui(self._island.error, notice)

        while True:
            job = self._jobs.get()
            if job[0] == "nudge":
                self._nudge()
                continue
            if job[0] == "load_smart":
                self._load_smart()
                continue
            if job[0] == "restart":
                time.sleep(RESTART_DELAY_SECONDS)  # leave the paste result on screen for a moment
                self._ui(self._restart)
                return
            _, audio, app_name = job
            self._process(audio, app_name)

    def _load_smart(self) -> None:
        print(f"Loading smart cleanup model {config.CLEANUP_MODEL} (first run downloads it, ~2 GB)...")
        self._ui(self._island.busy, "Loading cleanup model")
        try:
            cleanup.warm_up()
            self._ui(self._island.done, "Smart cleanup ready")
        except Exception as exc:  # noqa: BLE001 - smart cleanup is optional; fall back to light
            print(f"Smart cleanup model failed to load, using light: {exc}")
            self._ui(self.set_mode, "light")
            self._ui(self._island.error, "Smart cleanup unavailable")

    def _nudge(self) -> None:
        try:
            transcriber.nudge()
            if config.CLEANUP_MODE == "smart":
                cleanup.nudge()
        except Exception as exc:  # noqa: BLE001 - a warm-up miss only costs speed
            print(f"Warm-up nudge failed: {exc}")

    def _process(self, audio, app_name: str) -> None:
        started = time.monotonic()
        try:
            raw = transcriber.transcribe(audio)
        except Exception as exc:  # noqa: BLE001 - one bad clip must not kill the worker loop
            print(f"Transcription failed: {exc}")
            self._finish(ICON_READY, self._island.error, "Transcription failed")
            return
        transcribe_s = time.monotonic() - started
        if not raw:
            self._finish(ICON_READY, self._island.error, "Didn't catch that")
            return

        text, how, cleanup_s = raw, "off", 0.0
        if config.CLEANUP_MODE != "off":
            if config.CLEANUP_MODE == "smart":
                self._ui(self._island.busy, "Cleaning up")
            t0 = time.monotonic()
            try:
                text, how = cleanup.clean(raw)
            except Exception as exc:  # noqa: BLE001 - fall back to the raw text rather than lose it
                print(f"Cleanup failed, pasting raw text: {exc}")
                how = "failed"
            cleanup_s = time.monotonic() - t0

        # Save first, so nothing is lost if the paste does not land.
        history.save(text, raw, app_name, len(audio) / config.SAMPLE_RATE, transcribe_s, how, cleanup_s)
        self._last_text, self._last_raw = text, raw
        print(f"[{app_name}] ({transcribe_s:.1f}s + cleanup {how} {cleanup_s:.1f}s) {text}")
        try:
            if paster.paste(text + " "):
                self._finish(ICON_READY, self._island.done)
            else:
                self._finish("⚠️", self._island.error, "Press ⌘V to paste")
        except Exception as exc:  # noqa: BLE001 - one bad clip must not kill the worker loop
            print(f"Paste failed, text is in history: {exc}")
            self._finish("⚠️", self._island.error, "Paste failed, text in history")

    # ---- Menu ----
    def copy_last(self, _sender) -> None:
        if self._last_text:
            paster.copy_to_clipboard(self._last_text)
        self.title = ICON_READY

    def copy_last_raw(self, _sender) -> None:
        if self._last_raw:
            paster.copy_to_clipboard(self._last_raw)
        self.title = ICON_READY

    def set_mode(self, mode: str) -> None:
        if mode == "smart" and not cleanup.available():
            print(cleanup.INSTALL_HINT)
            self._island.error("Smart cleanup not installed")
            return
        config.CLEANUP_MODE = mode
        for name, item in self._mode_items.items():
            item.state = name == mode
        settings.save()
        if mode == "smart" and self._ready:
            self._jobs.put(("load_smart",))

    def set_hotkey(self, key_id: str) -> None:
        """Switch the dictation key now, and remember it."""
        self._cancel_recording()  # the old key's release would never arrive
        self._watcher.set_key(key_id)
        config.HOTKEY = key_id
        for name, item in self._key_items.items():
            item.state = name == key_id
        settings.save()
        print(f"Dictation key: {KEYS[key_id].label}")

    def open_history(self, _sender) -> None:
        path = history.history_file()
        target = path if path.exists() else config.HISTORY_DIR
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(target if target.exists() else target.parent)], check=False)

    def restart(self, _sender) -> None:
        """Start a fresh process. If this one is too stuck to open the menu, open fnspeak again instead."""
        print("Restarting from the menu...")
        self._restart()

    def _restart(self) -> None:
        sys.stdout.flush()
        if os.environ.get("FNSPEAK_APP"):
            os._exit(RESTART_EXIT_CODE)  # fnspeak.app starts a new one, which keeps the app's permissions
        os.execv(sys.executable, [sys.executable, "-u", "-m", "dictation.app"])


def _write_notice(text: str) -> None:
    try:
        NOTICE_FILE.parent.mkdir(parents=True, exist_ok=True)
        NOTICE_FILE.write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"Could not save the notice for after the restart: {exc}")


def _take_notice() -> str:
    """Return the message left by the previous process, once."""
    try:
        text = NOTICE_FILE.read_text(encoding="utf-8").strip()
        NOTICE_FILE.unlink()
    except OSError:
        return ""
    return text


def main() -> None:
    from ApplicationServices import AXIsProcessTrusted

    if not AXIsProcessTrusted():
        print(
            "WARNING: no Accessibility permission, so auto-paste will not work (text still goes to history).\n"
            "Grant it to fnspeak in System Settings > Privacy & Security > System & App Protection Override\n"
            "(Accessibility on older macOS)."
        )
    settings.load()
    if config.HOTKEY not in KEYS:
        print(f"Unknown HOTKEY {config.HOTKEY!r} in config.py, using {DEFAULT_KEY}. Choose one of: {', '.join(KEYS)}")
        config.HOTKEY = DEFAULT_KEY
    if config.CLEANUP_MODE == "smart" and not cleanup.available():
        print(f"{cleanup.INSTALL_HINT} Using light cleanup.")
        config.CLEANUP_MODE = "light"  # not saved here, so installing it later brings smart mode back
    DictationApp().run()


if __name__ == "__main__":
    main()
