"""Watch the dictation key (Fn or a right-side modifier) with a listen-only Quartz event tap.

Needs Input Monitoring permission for the app that runs Python (fnspeak.app, or Terminal when run from it).

The tap only listens, so the key still reaches the app in front. That is why only keys that do nothing when held
alone are offered: Fn and the right-side modifiers. The press/release logic lives in HotkeyState, which has no
macOS dependency, so it can be tested anywhere.
"""

from collections.abc import Callable
from dataclasses import dataclass

from . import logs

# Generic modifier flags (CGEventFlags), set while either side of that modifier is down.
_SHIFT, _CONTROL, _OPTION, _COMMAND, _FN = 0x20000, 0x40000, 0x80000, 0x100000, 0x800000

# Side-specific bits in the same flags word (NX_DEVICE*KEYMASK in IOKit's IOLLEvent.h).
_L_CTL, _L_SHIFT, _R_SHIFT, _L_CMD, _R_CMD, _L_ALT, _R_ALT, _R_CTL = 0x1, 0x2, 0x4, 0x8, 0x10, 0x20, 0x40, 0x2000


@dataclass(frozen=True)
class Key:
    label: str
    keycode: int
    side_bit: int  # set only while this physical key is down; 0 for Fn, which has one key
    generic: int  # set while this key, or the other side of the same modifier, is down
    family_bits: int  # both sides' bits, to tell whether the keyboard reports sides at all


# Order is the order shown in the menu. Keys are the values stored in settings.json and config.HOTKEY.
KEYS: dict[str, Key] = {
    "fn": Key("Fn / 🌐", 63, 0, _FN, 0),
    "right_option": Key("Right Option", 61, _R_ALT, _OPTION, _L_ALT | _R_ALT),
    "right_command": Key("Right Command", 54, _R_CMD, _COMMAND, _L_CMD | _R_CMD),
    "right_control": Key("Right Control", 62, _R_CTL, _CONTROL, _L_CTL | _R_CTL),
    "right_shift": Key("Right Shift", 60, _R_SHIFT, _SHIFT, _L_SHIFT | _R_SHIFT),
}
DEFAULT_KEY = "fn"

PRESS, RELEASE, COMBO = "press", "release", "combo"


def is_down(key: Key, flags: int) -> bool:
    """Whether `key` is held, from the flags of a modifier event."""
    if key.side_bit and flags & key.family_bits:
        return bool(flags & key.side_bit)
    # Fn, or a keyboard that doesn't report which side: fall back to the shared flag.
    return bool(flags & key.generic)


class HotkeyState:
    """Turns key events into PRESS / RELEASE / COMBO for the chosen key. Pure logic, no macOS calls."""

    def __init__(self, key_id: str = DEFAULT_KEY) -> None:
        self.key_id = key_id if key_id in KEYS else DEFAULT_KEY
        self.down = False

    @property
    def key(self) -> Key:
        return KEYS[self.key_id]

    def set_key(self, key_id: str) -> None:
        if key_id not in KEYS:
            raise ValueError(f"Unknown dictation key {key_id!r}; choose one of {', '.join(KEYS)}")
        self.key_id = key_id
        self.down = False

    def on_modifier(self, keycode: int, flags: int) -> str | None:
        """A modifier key went up or down (kCGEventFlagsChanged)."""
        if keycode == self.key.keycode:
            now_down = is_down(self.key, flags)
            if now_down and not self.down:
                self.down = True
                return PRESS
            if not now_down and self.down:
                self.down = False
                return RELEASE
            return None
        # Dictation key + Cmd/Ctrl/another modifier is a shortcut, not dictation.
        return COMBO if self.down else None

    def on_key(self) -> str | None:
        """Any other key went down (kCGEventKeyDown)."""
        # Dictation key + a letter, arrow or F-key is a shortcut (Right Command + C), not dictation.
        return COMBO if self.down else None


class HotkeyWatcher:
    """Calls on_press / on_release when the dictation key goes down / up, and on_combo if another key is pressed
    while it is held."""

    def __init__(
        self,
        on_press: Callable[[], None],
        on_release: Callable[[], None],
        on_combo: Callable[[], None],
        key_id: str = DEFAULT_KEY,
    ):
        self._handlers = {PRESS: on_press, RELEASE: on_release, COMBO: on_combo}
        self.state = HotkeyState(key_id)
        self._tap = None
        self._quartz = None  # imported in start(), so this module loads without macOS (tests)

    def set_key(self, key_id: str) -> None:
        """Switch keys. Call on the main thread; the caller cancels any recording in progress."""
        self.state.set_key(key_id)

    def start(self) -> None:
        import Quartz

        self._quartz = Quartz
        mask = Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged) | Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
        self._tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly,
            mask,
            self._callback,
            None,
        )
        if self._tap is None:
            raise PermissionError(
                "Could not watch the keyboard. Grant Input Monitoring (and Accessibility) to fnspeak, or to Terminal "
                "if you run it from there, in System Settings > Privacy & Security, then restart it."
            )
        source = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetMain(), source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self._tap, True)

    def _callback(self, _proxy, event_type, event, _refcon):
        Quartz = self._quartz

        # macOS disables slow taps; switch it back on.
        if event_type in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
            Quartz.CGEventTapEnable(self._tap, True)
            return event

        action = None
        if event_type == Quartz.kCGEventFlagsChanged:
            keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
            action = self.state.on_modifier(keycode, Quartz.CGEventGetFlags(event))
        elif event_type == Quartz.kCGEventKeyDown:
            action = self.state.on_key()
        if action:
            # An exception here would reach macOS's event tap and can take the app down: log it instead.
            logs.guarded(f"dictation key {action}")(self._handlers[action])()
        return event
