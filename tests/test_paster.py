import pytest

from dictation import config, paster


class Clipboard:
    """Stands in for the real clipboard, so tests never touch yours."""

    def __init__(self):
        self.text = "old"


@pytest.fixture
def clipboard(monkeypatch):
    board = Clipboard()
    monkeypatch.setattr(config, "RESTORE_CLIPBOARD", True)
    monkeypatch.setattr(paster.time, "sleep", lambda _: None)
    monkeypatch.setattr(paster, "_snapshot_clipboard", lambda _pb: board.text)
    monkeypatch.setattr(paster, "_restore_clipboard", lambda _pb, old: setattr(board, "text", old))
    monkeypatch.setattr(paster, "copy_to_clipboard", lambda text: setattr(board, "text", text))
    return board


def _setup(monkeypatch, can_post, menu_works=False):
    used = []
    monkeypatch.setattr(paster.Quartz, "CGPreflightPostEventAccess", lambda: can_post)
    monkeypatch.setattr(paster, "_press_cmd_v", lambda: used.append("cmd_v"))
    monkeypatch.setattr(paster, "_press_paste_menu", lambda: used.append("menu") or menu_works)
    return used


def test_full_access_sends_cmd_v(monkeypatch, clipboard):
    used = _setup(monkeypatch, can_post=True)
    assert paster.paste("hello") is True
    assert (used, clipboard.text) == (["cmd_v"], "old")


def test_chosen_apps_uses_the_menu(monkeypatch, clipboard):
    used = _setup(monkeypatch, can_post=False, menu_works=True)
    assert paster.paste("hello") is True
    assert (used, clipboard.text) == (["menu"], "old")


def test_failed_paste_leaves_text_on_the_clipboard(monkeypatch, clipboard):
    used = _setup(monkeypatch, can_post=False, menu_works=False)
    assert paster.paste("hello") is False
    assert (used, clipboard.text) == (["menu"], "hello")


def _item(char, modifiers):
    return {"AXMenuItemCmdChar": char, "AXMenuItemCmdModifiers": modifiers}


def _menu_bar(*items):
    return {"AXChildren": [{"AXChildren": [{"AXChildren": list(items)}]}]}


def test_finds_plain_cmd_v_only(monkeypatch):
    monkeypatch.setattr(paster, "_ax_get", lambda element, name: element.get(name))
    paste_plain, match_style, copy = _item("V", 0), _item("V", 3), _item("C", 0)
    assert paster._find_paste_item(_menu_bar(copy, match_style, paste_plain)) is paste_plain
    assert paster._find_paste_item(_menu_bar(copy, match_style)) is None


def test_menu_search_gives_up_on_a_slow_app(monkeypatch):
    monkeypatch.setattr(paster, "_ax_get", lambda element, name: element.get(name))
    monkeypatch.setattr(paster, "MENU_SEARCH_SECONDS", -1)
    assert paster._find_paste_item(_menu_bar(_item("V", 0))) is None
