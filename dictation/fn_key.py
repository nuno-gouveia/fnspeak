"""Watch the Fn (globe) key with a listen-only Quartz event tap.

Needs Input Monitoring permission for the app that runs Python (fnspeak.app, or Terminal when run from it).
"""

from collections.abc import Callable

import Quartz

FN_KEYCODE = 63


class FnKeyWatcher:
    """Calls on_press / on_release when Fn goes down / up, and on_combo if another key is pressed while Fn is held."""

    def __init__(self, on_press: Callable[[], None], on_release: Callable[[], None], on_combo: Callable[[], None]):
        self._on_press = on_press
        self._on_release = on_release
        self._on_combo = on_combo
        self._fn_down = False
        self._tap = None

    def start(self) -> None:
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
        # macOS disables slow taps; switch it back on.
        if event_type in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
            Quartz.CGEventTapEnable(self._tap, True)
            return event

        if event_type == Quartz.kCGEventFlagsChanged:
            keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
            if keycode == FN_KEYCODE:
                is_down = bool(Quartz.CGEventGetFlags(event) & Quartz.kCGEventFlagMaskSecondaryFn)
                if is_down and not self._fn_down:
                    self._fn_down = True
                    self._on_press()
                elif not is_down and self._fn_down:
                    self._fn_down = False
                    self._on_release()
            elif self._fn_down:
                # Fn + Cmd/Ctrl/etc. is a shortcut, not dictation.
                self._on_combo()
        elif event_type == Quartz.kCGEventKeyDown and self._fn_down:
            # Fn + arrow / F-key / letter is a shortcut, not dictation.
            self._on_combo()
        return event
