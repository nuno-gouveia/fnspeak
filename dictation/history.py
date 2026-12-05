"""Append every transcription to a daily Markdown file, before any paste is attempted."""

from datetime import datetime
from pathlib import Path

from . import config


def history_file(now: datetime | None = None) -> Path:
    now = now or datetime.now()
    return config.HISTORY_DIR / f"dictation_history_{now:%Y-%m-%d}.md"


def save(
    text: str,
    raw: str,
    app_name: str,
    audio_seconds: float,
    transcribe_seconds: float,
    cleanup: str = "off",
    cleanup_seconds: float = 0.0,
) -> Path:
    """Write the pasted text, plus the raw transcription when the cleanup pass changed it."""
    now = datetime.now()
    path = history_file(now)
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with path.open("a", encoding="utf-8") as f:
        if is_new:
            f.write(f"# Dictation history {now:%Y-%m-%d}\n\n")
        timing = f"{audio_seconds:.1f}s audio, {transcribe_seconds:.1f}s to transcribe"
        if cleanup != "off":
            timing += f", cleanup {cleanup} {cleanup_seconds:.1f}s"
        f.write(f"## {now:%H:%M:%S} · {app_name} · {timing}\n\n")
        f.write(f"{text}\n\n")
        if raw != text:
            f.write(f"<details><summary>Raw</summary>\n\n{raw}\n\n</details>\n\n")
    return path
