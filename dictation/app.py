"""Menu bar app: hold the dictation key (Fn by default) to dictate, release to paste at the cursor.

Menu bar icon: 🎙 ready · 🔴 listening · ⏳ transcribing · ⚠️ last paste may have failed (text is in history).
The floating island at the bottom of the screen shows the same states while you work.
"""

import os
import queue
import subprocess
import sys
import threading
import time

import AppKit
import rumps
from Foundation import NSActivityLatencyCritical, NSActivityUserInitiatedAllowingIdleSystemSleep, NSProcessInfo
from PyObjCTools import AppHelper

from . import cleanup, config, history, logs, paster, settings, transcriber
from .hotkey import DEFAULT_KEY, KEYS, HotkeyWatcher
from .overlay import Island
from .recorder import Recorder

ICON_READY, ICON_REC, ICON_BUSY, ICON_LOADING = "🎙", "🔴", "⏳", "💤"

# fnspeak.app runs this process and restarts it when it exits with this code (see macos/Launcher.swift).
RESTART_EXIT_CODE = 75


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
            rumps.MenuItem("Open log", callback=self.open_log),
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
    @logs.guarded("dictation key press")
    def _on_press(self) -> None:
        if not self._ready or self._recording:
            return
        try:
            self._recorder.start()
        except Exception as exc:  # noqa: BLE001 - mic missing or permission denied; keep the app alive
            logs.log_exception("opening the microphone", exc)
            self._island.error("Microphone unavailable")
            return
        self._recording = True
        self._pressed_at = time.monotonic()
        self.title = ICON_REC
        self._island.listening()
        # Warm the models while you speak, so a cold start after idle overlaps with talking, not waiting.
        self._jobs.put(("nudge",))
        _sound("Tink")

    @logs.guarded("dictation key release")
    def _on_release(self) -> None:
        if not self._recording:
            return
        self._recording = False
        held = time.monotonic() - self._pressed_at
        audio = self._recorder.stop()
        if held < config.MIN_HOLD_SECONDS:
            self.title = ICON_READY
            self._island.hide()
            return
        _sound("Pop")
        self.title = ICON_BUSY
        self._island.busy("Transcribing")
        self._jobs.put(("clip", audio, paster.frontmost_app_name()))

    @logs.guarded("shortcut while holding the dictation key")
    def _on_combo(self) -> None:
        self._cancel_recording()

    def _cancel_recording(self) -> None:
        if self._recording:
            self._recording = False
            self._recorder.stop()
            self.title = ICON_READY
            self._island.hide()

    # ---- Background transcription ----
    def _ui(self, fn, *args) -> None:
        AppHelper.callAfter(fn, *args)

    def _finish(self, icon: str, island_call, *args) -> None:
        self._ui(setattr, self, "title", icon)
        self._ui(island_call, *args)

    def _worker(self) -> None:
        threading.current_thread().name = "worker"
        try:
            started = time.monotonic()
            transcriber.keep_in_memory()
            print(f"Loading {config.ENGINE} model (first run downloads it, ~1-2 GB)...")
            transcriber.warm_up()
            if config.CLEANUP_MODE == "smart":
                self._load_smart()
        except Exception as exc:  # noqa: BLE001 - say so, instead of sitting on 💤 forever
            logs.log_exception("loading the speech model", exc)
            self._finish("⚠️", self._island.error, "Model failed to load, see log")
            return
        self._ready = True
        self._ui(setattr, self, "title", ICON_READY)
        print(
            f"Ready in {time.monotonic() - started:.1f}s, peak memory {logs.memory_mb()} MB. "
            f"Hold {KEYS[config.HOTKEY].label} to dictate."
        )

        while True:
            job = self._jobs.get()
            try:
                if job[0] == "nudge":
                    self._nudge()
                elif job[0] == "load_smart":
                    self._load_smart()
                else:
                    _, audio, app_name = job
                    self._process(audio, app_name)
            except Exception as exc:  # noqa: BLE001 - one bad job must not stop dictation
                logs.log_exception(f"worker job {job[0]}", exc)
                self._finish(ICON_READY, self._island.error, "Something failed, see log")

    def _load_smart(self) -> None:
        print(f"Loading smart cleanup model {config.CLEANUP_MODEL} (first run downloads it, ~2 GB)...")
        self._ui(self._island.busy, "Loading cleanup model")
        try:
            cleanup.warm_up()
            self._ui(self._island.done, "Smart cleanup ready")
        except Exception as exc:  # noqa: BLE001 - smart cleanup is optional; fall back to light
            logs.log_exception("loading the smart cleanup model, using light", exc)
            self._ui(self.set_mode, "light")
            self._ui(self._island.error, "Smart cleanup unavailable")

    def _nudge(self) -> None:
        try:
            transcriber.nudge()
            if config.CLEANUP_MODE == "smart":
                cleanup.nudge()
        except Exception as exc:  # noqa: BLE001 - a warm-up miss only costs speed
            logs.log_exception("warm-up nudge", exc)

    def _process(self, audio, app_name: str) -> None:
        started = time.monotonic()
        try:
            raw = transcriber.transcribe(audio)
        except Exception as exc:  # noqa: BLE001 - one bad clip must not kill the worker loop
            logs.log_exception(f"transcribing {len(audio) / config.SAMPLE_RATE:.1f}s of audio", exc)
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
                logs.log_exception("cleanup, pasting raw text", exc)
                how = "failed"
            cleanup_s = time.monotonic() - t0

        # Save first, so nothing is lost if the paste does not land.
        history.save(text, raw, app_name, len(audio) / config.SAMPLE_RATE, transcribe_s, how, cleanup_s)
        self._last_text, self._last_raw = text, raw
        said = text if config.LOG_TEXT else f"{len(text.split())} words"
        print(
            f"Clip: {len(audio) / config.SAMPLE_RATE:.1f}s audio in {app_name}, transcribed in {transcribe_s:.1f}s, "
            f"cleanup {how} {cleanup_s:.1f}s, peak memory {logs.memory_mb()} MB: {said}"
        )
        try:
            paster.paste(text + " ")
            self._finish(ICON_READY, self._island.done)
        except Exception as exc:  # noqa: BLE001 - one bad clip must not kill the worker loop
            logs.log_exception(f"pasting into {app_name}, text is in history", exc)
            self._finish("⚠️", self._island.error, "Paste failed, text in history")

    # ---- Menu ----
    @logs.guarded("menu: copy last transcription")
    def copy_last(self, _sender) -> None:
        if self._last_text:
            paster.copy_to_clipboard(self._last_text)
        self.title = ICON_READY

    @logs.guarded("menu: copy last raw transcription")
    def copy_last_raw(self, _sender) -> None:
        if self._last_raw:
            paster.copy_to_clipboard(self._last_raw)
        self.title = ICON_READY

    @logs.guarded("menu: cleanup mode")
    def set_mode(self, mode: str) -> None:
        config.CLEANUP_MODE = mode
        for name, item in self._mode_items.items():
            item.state = name == mode
        settings.save()
        if mode == "smart" and self._ready:
            self._jobs.put(("load_smart",))

    @logs.guarded("menu: dictation key")
    def set_hotkey(self, key_id: str) -> None:
        """Switch the dictation key now, and remember it."""
        self._cancel_recording()  # the old key's release would never arrive
        self._watcher.set_key(key_id)
        config.HOTKEY = key_id
        for name, item in self._key_items.items():
            item.state = name == key_id
        settings.save()
        print(f"Dictation key: {KEYS[key_id].label}")

    @logs.guarded("menu: open history")
    def open_history(self, _sender) -> None:
        path = history.history_file()
        target = path if path.exists() else config.HISTORY_DIR
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(target if target.exists() else target.parent)], check=False)

    @logs.guarded("menu: open log")
    def open_log(self, _sender) -> None:
        subprocess.run(["open", str(logs.LOG_PATH if logs.LOG_PATH.exists() else logs.LOG_PATH.parent)], check=False)

    def restart(self, _sender) -> None:
        """Start a fresh process. If this one is too stuck to open the menu, open fnspeak again instead."""
        print("Restarting from the menu...")
        sys.stdout.flush()
        if os.environ.get("FNSPEAK_APP"):
            os._exit(RESTART_EXIT_CODE)  # fnspeak.app starts a new one, which keeps the app's permissions
        os.execv(sys.executable, [sys.executable, "-u", "-m", "dictation.app"])


def main() -> None:
    logs.setup()
    from ApplicationServices import AXIsProcessTrusted

    if not AXIsProcessTrusted():
        print(
            "WARNING: no Accessibility permission, so auto-paste will not work (text still goes to history).\n"
            "Grant it to fnspeak in System Settings > Privacy & Security > Accessibility."
        )
    settings.load()
    if config.HOTKEY not in KEYS:
        print(f"Unknown HOTKEY {config.HOTKEY!r} in config.py, using {DEFAULT_KEY}. Choose one of: {', '.join(KEYS)}")
        config.HOTKEY = DEFAULT_KEY
    app = DictationApp()
    logs.Watchdog(post=AppHelper.callAfter).start()
    app.run()


if __name__ == "__main__":
    main()
