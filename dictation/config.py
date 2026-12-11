"""Settings. Edit these values, then restart the app."""

from pathlib import Path

# "parakeet" = fast (~0.25s per clip), auto-detects English/Portuguese.
# "whisper"  = slower (~2-4s), but accepts VOCABULARY_PROMPT below.
ENGINE = "parakeet"

PARAKEET_MODEL = "mlx-community/parakeet-tdt-0.6b-v3"
WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"

# Whisper only. None = auto-detect each clip. "en" or "pt" forces one and is ~2x faster.
LANGUAGE: str | None = None

# Whisper only. Words it should spell correctly.
VOCABULARY_PROMPT = "GitHub, Slack, Python, Kubernetes, PostgreSQL."

# Both engines. Whole-word, case-insensitive replacements applied after transcription.
# Add anything the model keeps getting wrong: "git hub": "GitHub".
WORD_FIXES: dict[str, str] = {
    "git hub": "GitHub",
    "postgres q l": "PostgreSQL",
    "kubernetes": "Kubernetes",
}

# Where every transcription is saved, one Markdown file per day.
HISTORY_DIR = Path(__file__).resolve().parent.parent / "history"

# The key you hold to dictate, at startup. Pick it from the menu (Settings > Dictation key) and the choice is saved
# to settings.json, which overrides this. One of: "fn", "right_option", "right_command", "right_control",
# "right_shift".
HOTKEY = "fn"

# Ignore dictation key taps shorter than this (seconds), so a quick press does nothing.
MIN_HOLD_SECONDS = 0.3

# Clips quieter than this RMS level are treated as silence.
SILENCE_RMS = 0.004

# Also write what you said to logs/dictation.log. Off by default, so the log can be shared to analyse a problem
# without your dictations in it (they're always saved in history/).
LOG_TEXT = False

# Restore what was on the clipboard before the paste.
RESTORE_CLIPBOARD = True

# Play a short sound when recording starts and stops.
SOUNDS = True

SAMPLE_RATE = 16_000

# ---- Cleanup pass (runs after transcription; switch it from the menu bar too, which is saved to settings.json) ----
# "off"   = paste exactly what was heard.
# "light" = instant, rules only: drops um/uh/hmm and stutter repeats ("the the", "with the with the").
# "smart" = local LLM that also removes false starts and fixes punctuation. Adds 2-5s per clip and needs ~2 GB RAM.
#           If it drops any meaningful word, the light result is pasted instead.
# Raw and cleaned text are both saved to history.
CLEANUP_MODE = "light"

# Smart mode model, run through MLX. Downloaded the first time smart mode is used.
CLEANUP_MODEL = "mlx-community/Qwen2.5-3B-Instruct-4bit"

# Smart mode: clips with fewer words only get the light cleanup, so short ones stay instant.
CLEANUP_MIN_WORDS = 8

# Smart mode: reject output with fewer words than this share of the original (it summarised or answered).
CLEANUP_MIN_RATIO = 0.6
