"""Dictation key logic. Runs anywhere: HotkeyState has no macOS dependency."""

import pytest

from dictation.hotkey import COMBO, KEYS, PRESS, RELEASE, HotkeyState, is_down

FN = 0x800000
OPTION, L_ALT, R_ALT = 0x80000, 0x20, 0x40
COMMAND, L_CMD, R_CMD = 0x100000, 0x8, 0x10


def test_fn_press_and_release():
    s = HotkeyState("fn")
    assert s.on_modifier(63, FN) == PRESS
    assert s.on_modifier(63, 0) == RELEASE


@pytest.mark.parametrize("key_id", list(KEYS))
def test_each_key_presses_and_releases(key_id):
    key = KEYS[key_id]
    s = HotkeyState(key_id)
    assert s.on_modifier(key.keycode, key.generic | key.side_bit) == PRESS
    assert s.on_modifier(key.keycode, key.generic | key.side_bit) is None  # no double press
    assert s.on_modifier(key.keycode, 0) == RELEASE
    assert s.on_modifier(key.keycode, 0) is None


def test_left_option_does_not_trigger_right_option():
    s = HotkeyState("right_option")
    assert s.on_modifier(58, OPTION | L_ALT) is None  # left Option down, not held: nothing
    assert s.on_modifier(58, 0) is None


def test_right_option_released_while_left_option_still_held():
    s = HotkeyState("right_option")
    assert s.on_modifier(61, OPTION | R_ALT) == PRESS
    assert s.on_modifier(58, OPTION | R_ALT | L_ALT) == COMBO  # left Option joins: a shortcut
    # Right Option goes up, left still down: the shared Option flag stays set, the side bit does not.
    assert s.on_modifier(61, OPTION | L_ALT) == RELEASE


def test_keyboard_without_side_bits_falls_back_to_shared_flag():
    key = KEYS["right_command"]
    assert is_down(key, COMMAND)
    assert not is_down(key, 0)
    assert not is_down(key, COMMAND | L_CMD)  # sides reported, and it is the left one


def test_other_key_while_held_is_a_combo():
    s = HotkeyState("right_command")
    assert s.on_key() is None  # typing normally does nothing
    s.on_modifier(54, COMMAND | R_CMD)
    assert s.on_key() == COMBO  # Right Command + C


def test_modifier_while_fn_held_is_a_combo():
    s = HotkeyState("fn")
    s.on_modifier(63, FN)
    assert s.on_modifier(55, FN | COMMAND | L_CMD) == COMBO


def test_old_key_ignored_after_switch():
    s = HotkeyState("fn")
    s.on_modifier(63, FN)
    s.set_key("right_option")
    assert not s.down
    assert s.on_modifier(63, 0) is None  # Fn released after the switch: ignored
    assert s.on_modifier(61, OPTION | R_ALT) == PRESS


def test_unknown_key():
    assert HotkeyState("caps_lock").key_id == "fn"
    with pytest.raises(ValueError):
        HotkeyState().set_key("caps_lock")
