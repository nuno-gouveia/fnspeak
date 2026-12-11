"""Diagnostics for logs/dictation.log, so a crash or a jam can be traced afterwards.

fnspeak.app sends this process's stdout and stderr to logs/dictation.log. setup() adds:
- a timestamp on every line, tracebacks included;
- a header per start: fnspeak commit, macOS, chip, memory, package versions and settings;
- uncaught exceptions, from any thread, with their traceback;
- native crashes (segfault, abort, bus error), which kill Python without a traceback: faulthandler writes every
  thread's Python stack to the log first;
- a watchdog that writes every thread's stack when the main thread stops responding (the app "jams");
- a cap on the log's size.

guarded() wraps code that macOS calls (key events, menu items, timers): an exception there is logged and swallowed,
because letting it reach Objective-C can abort the whole app.
"""

import atexit
import faulthandler
import functools
import os
import platform
import resource
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from datetime import datetime
from importlib import metadata
from pathlib import Path

from . import config

REPO = Path(__file__).resolve().parent.parent
LOG_PATH = REPO / "logs" / "dictation.log"
MAX_LOG_BYTES = 10_000_000  # trimmed at start-up to the last KEEP_LOG_BYTES once it grows past this
KEEP_LOG_BYTES = 2_000_000
PACKAGES = ("parakeet-mlx", "mlx", "mlx-lm", "mlx-whisper", "sounddevice", "numpy", "rumps", "pyobjc-core")


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


class TimestampedStream:
    """Puts a timestamp at the start of every line written through it."""

    def __init__(self, stream) -> None:
        self._stream = stream
        self._at_line_start = True
        self._lock = threading.Lock()

    def write(self, text: str) -> int:
        if not text:
            return 0
        with self._lock:
            out = []
            for piece in text.splitlines(keepends=True):
                if self._at_line_start:
                    out.append(f"{_stamp()} ")
                out.append(piece)
                self._at_line_start = piece.endswith("\n")
            self._stream.write("".join(out))
            self._stream.flush()
        return len(text)

    def flush(self) -> None:
        self._stream.flush()

    def fileno(self) -> int:
        return self._stream.fileno()

    def isatty(self) -> bool:
        return False

    def __getattr__(self, name):
        return getattr(self._stream, name)


def trim_log(path: Path = LOG_PATH, max_bytes: int = MAX_LOG_BYTES, keep_bytes: int = KEEP_LOG_BYTES) -> bool:
    """Keep only the end of an oversized log. Trimmed in place, because fnspeak.app keeps the file open."""
    try:
        size = path.stat().st_size
        if size <= max_bytes:
            return False
        with path.open("rb") as f:
            f.seek(size - keep_bytes)
            tail = f.read()
        tail = tail[tail.find(b"\n") + 1 :]  # start on a whole line
        with path.open("r+b") as f:
            f.truncate(0)
            f.write(b"[log trimmed: older lines removed]\n" + tail)
        return True
    except OSError:
        return False


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "?"


def _versions() -> str:
    found = []
    for name in PACKAGES:
        try:
            found.append(f"{name} {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            continue
    return ", ".join(found)


def memory_mb() -> int:
    """Peak memory of this process so far, in MB (ru_maxrss is bytes on macOS, KB on Linux)."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak / (1024 * 1024 if sys.platform == "darwin" else 1024))


def header() -> str:
    commit = _run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"])
    dirty = (
        " (with local changes)"
        if _run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=no"])
        else ""
    )
    if sys.platform == "darwin":
        chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
        ram_gb = int(_run(["sysctl", "-n", "hw.memsize"]) or 0) // 1024**3
        system = f"macOS {platform.mac_ver()[0]}, {chip}, {ram_gb} GB RAM"
    else:
        system = platform.platform()
    lines = [
        "=" * 70,
        f"fnspeak starting, pid {os.getpid()}",
        f"Code: commit {commit}{dirty}",
        f"System: {system}, Python {platform.python_version()}",
        f"Packages: {_versions()}",
        f"Settings: engine {config.ENGINE}, cleanup {config.CLEANUP_MODE}, key {getattr(config, 'HOTKEY', 'fn')}",
    ]
    return "\n".join(lines)


def log_exception(where: str, exc: BaseException) -> None:
    print(f"ERROR in {where}: {type(exc).__name__}: {exc}")
    print("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip())


def guarded(where: str, default=None) -> Callable:
    """Decorator for code macOS calls: log an exception and return `default` instead of raising."""

    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - one bad event must not take the app down
                log_exception(where, exc)
                return default

        return run

    return wrap


class Watchdog:
    """Writes every thread's stack to the log when the main thread stops answering.

    A background thread asks the main thread to answer every `interval` seconds, through `post` (AppHelper.callAfter
    in the app). If no answer comes for `stall_after` seconds, the stacks show where the main thread is stuck. It
    logs once per stall, and again when the main thread recovers.
    """

    def __init__(self, post: Callable, interval: float = 5.0, stall_after: float = 20.0, clock=time.monotonic):
        self._post = post
        self._interval = interval
        self._stall_after = stall_after
        self._clock = clock
        self.last_answer = clock()
        self.stalled = False

    def answer(self) -> None:
        self.last_answer = self._clock()

    def check(self) -> str | None:
        """One watchdog step. Returns "stalled" or "recovered" when that changes, else None."""
        waited = self._clock() - self.last_answer
        if waited >= self._stall_after and not self.stalled:
            self.stalled = True
            return "stalled"
        if waited < self._stall_after and self.stalled:
            self.stalled = False
            return "recovered"
        return None

    def _loop(self) -> None:
        while True:
            self._post(self.answer)
            time.sleep(self._interval)
            change = self.check()
            if change == "stalled":
                print(f"WATCHDOG: the main thread has not responded for {self._stall_after:.0f}s. Stacks follow.")
                sys.stdout.flush()
                faulthandler.dump_traceback(file=sys.__stderr__, all_threads=True)
            elif change == "recovered":
                print("WATCHDOG: the main thread is responding again.")

    def start(self) -> None:
        threading.Thread(target=self._loop, name="watchdog", daemon=True).start()


def _thread_hook(args: threading.ExceptHookArgs) -> None:
    name = args.thread.name if args.thread else "?"
    log_exception(f"thread {name}", args.exc_value)


def _main_hook(exc_type, exc, tb) -> None:
    print(f"FATAL uncaught exception: {exc_type.__name__}: {exc}")
    print("".join(traceback.format_exception(exc_type, exc, tb)).rstrip())


def setup() -> None:
    """Call once, first thing at start-up."""
    if os.environ.get("FNSPEAK_APP"):  # the app's log file; a Terminal run prints to the screen instead
        trim_log()
    sys.stdout = TimestampedStream(sys.__stdout__)
    sys.stderr = TimestampedStream(sys.__stderr__)
    # Native crashes: faulthandler writes straight to the file descriptor, since Python itself may be broken.
    faulthandler.enable(file=sys.__stderr__, all_threads=True)
    sys.excepthook = _main_hook
    threading.excepthook = _thread_hook
    started = time.monotonic()
    atexit.register(
        lambda: print(f"fnspeak exiting after {time.monotonic() - started:.0f}s, peak memory {memory_mb()} MB")
    )
    print(header())
