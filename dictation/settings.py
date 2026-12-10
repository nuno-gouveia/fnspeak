"""Choices made in the menu (dictation key, cleanup mode), remembered across restarts.

Saved to settings.json in the repo folder, next to history/ and logs/, and git-ignored. config.py holds the
defaults; a value in settings.json overrides it. Delete the file to go back to the defaults.
"""

import json
from pathlib import Path

from . import config
from .hotkey import KEYS

PATH = Path(__file__).resolve().parent.parent / "settings.json"
CLEANUP_MODES = ("off", "light", "smart")


def load(path: Path = PATH) -> None:
    """Apply saved choices to config. A missing, unreadable or unknown value keeps config.py's default."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        print(f"Ignoring {path.name}, could not read it: {exc}")
        return
    if not isinstance(data, dict):
        print(f"Ignoring {path.name}: expected a JSON object")
        return
    if data.get("hotkey") in KEYS:
        config.HOTKEY = data["hotkey"]
    if data.get("cleanup_mode") in CLEANUP_MODES:
        config.CLEANUP_MODE = data["cleanup_mode"]


def save(path: Path = PATH) -> None:
    """Write the current choices. A failure is logged, never raised: the choice still applies until restart."""
    data = {"hotkey": config.HOTKEY, "cleanup_mode": config.CLEANUP_MODE}
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        print(f"Could not save {path.name}: {exc}")
