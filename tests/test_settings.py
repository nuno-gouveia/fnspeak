import json

import pytest

from dictation import config, settings


@pytest.fixture(autouse=True)
def defaults(monkeypatch):
    monkeypatch.setattr(config, "HOTKEY", "fn")
    monkeypatch.setattr(config, "CLEANUP_MODE", "light")


def test_missing_file_keeps_defaults(tmp_path):
    settings.load(tmp_path / "settings.json")
    assert (config.HOTKEY, config.CLEANUP_MODE) == ("fn", "light")


def test_save_then_load(tmp_path):
    path = tmp_path / "settings.json"
    config.HOTKEY, config.CLEANUP_MODE = "right_option", "smart"
    settings.save(path)
    config.HOTKEY, config.CLEANUP_MODE = "fn", "light"
    settings.load(path)
    assert (config.HOTKEY, config.CLEANUP_MODE) == ("right_option", "smart")
    assert not (tmp_path / "settings.json.tmp").exists()


@pytest.mark.parametrize(
    "content", ["not json", "[]", json.dumps({"hotkey": "caps_lock", "cleanup_mode": "loud"})]
)
def test_bad_file_keeps_defaults(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(content)
    settings.load(path)
    assert (config.HOTKEY, config.CLEANUP_MODE) == ("fn", "light")


def test_save_failure_does_not_raise(tmp_path):
    settings.save(tmp_path / "missing-folder" / "settings.json")
