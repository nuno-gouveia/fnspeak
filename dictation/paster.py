"""Paste text at the cursor: put it on the clipboard, send Cmd+V, then restore the old clipboard.

Sending Cmd+V needs Accessibility permission for the app running Python.
"""

import time

import AppKit
import Quartz

from . import config

V_KEYCODE = 9


def _snapshot_clipboard(pb) -> list[dict[str, bytes]]:
    items = []
    for item in pb.pasteboardItems() or []:
        saved = {}
        for t in item.types():
            data = item.dataForType_(t)
            if data is not None:
                saved[t] = data
        items.append(saved)
    return items


def _restore_clipboard(pb, items: list[dict]) -> None:
    pb.clearContents()
    if not items:
        return
    restored = []
    for saved in items:
        new_item = AppKit.NSPasteboardItem.alloc().init()
        for t, data in saved.items():
            new_item.setData_forType_(data, t)
        restored.append(new_item)
    pb.writeObjects_(restored)


def copy_to_clipboard(text: str) -> None:
    pb = AppKit.NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(text, AppKit.NSPasteboardTypeString)


def _press_cmd_v() -> None:
    source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    for is_down in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(source, V_KEYCODE, is_down)
        Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(0.01)


def paste(text: str) -> None:
    pb = AppKit.NSPasteboard.generalPasteboard()
    previous = _snapshot_clipboard(pb) if config.RESTORE_CLIPBOARD else None
    copy_to_clipboard(text)
    time.sleep(0.05)
    _press_cmd_v()
    if previous is not None:
        # Give the target app time to read the clipboard before swapping it back.
        time.sleep(0.4)
        _restore_clipboard(pb, previous)


def frontmost_app_name() -> str:
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return str(app.localizedName()) if app else "unknown app"
