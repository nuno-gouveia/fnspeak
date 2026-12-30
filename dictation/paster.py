"""Paste text at the cursor: put it on the clipboard, paste it, then restore the old clipboard.

There are two ways to paste, because of how macOS 27.3 split the Accessibility permission:

- Cmd+V, when macOS lets us send keystrokes: Accessibility before 27.3, "Override System Protections" since.
- The front app's own Paste menu item, when it doesn't. An app limited with "Choose Apps" can't send keystrokes, not
  even to the chosen apps, but it can use their menus through the Accessibility API.

If neither works, the text stays on the clipboard so you can press Cmd+V yourself.
"""

import time

import AppKit
import ApplicationServices as AX
import Quartz

from . import config

V_KEYCODE = 9

# An app that stops answering must not hold up dictation: limits for each Accessibility call and the whole search.
AX_CALL_TIMEOUT_SECONDS = 0.25
AX_PRESS_TIMEOUT_SECONDS = 1.0
MENU_SEARCH_SECONDS = 1.0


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


def _ax_get(element, attribute: str):
    """An attribute's value, or None if the app has none, refuses or doesn't answer in time."""
    AX.AXUIElementSetMessagingTimeout(element, AX_CALL_TIMEOUT_SECONDS)
    error, value = AX.AXUIElementCopyAttributeValue(element, attribute, None)
    return value if error == AX.kAXErrorSuccess else None


def _find_paste_item(menu_bar):
    """The menu item with plain Cmd+V as its shortcut, which works in any language."""
    deadline = time.monotonic() + MENU_SEARCH_SECONDS
    for title in _ax_get(menu_bar, "AXChildren") or []:
        for menu in _ax_get(title, "AXChildren") or []:
            for item in _ax_get(menu, "AXChildren") or []:
                if time.monotonic() > deadline:
                    return None
                # Modifiers 0 means Cmd alone, so this skips Paste and Match Style (Shift+Option+Cmd+V).
                if _ax_get(item, "AXMenuItemCmdChar") == "V" and _ax_get(item, "AXMenuItemCmdModifiers") == 0:
                    return item
    return None


def _press_paste_menu() -> bool:
    """Choose Paste in the front app's menu. False if macOS or the app didn't let us."""
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return False
    name = app.localizedName()
    element = AX.AXUIElementCreateApplication(app.processIdentifier())
    AX.AXUIElementSetMessagingTimeout(element, AX_CALL_TIMEOUT_SECONDS)
    error, menu_bar = AX.AXUIElementCopyAttributeValue(element, "AXMenuBar", None)
    if error != AX.kAXErrorSuccess or menu_bar is None:
        print(f"Paste menu: no access to {name} (error {error}). Is it in fnspeak's list of chosen apps?")
        return False
    item = _find_paste_item(menu_bar)
    if item is None:
        print(f"Paste menu: no Paste item found in {name}")
        return False
    AX.AXUIElementSetMessagingTimeout(item, AX_PRESS_TIMEOUT_SECONDS)  # it may answer only once it has pasted
    error = AX.AXUIElementPerformAction(item, "AXPress")
    print(f"Paste menu: pressed in {name} (result {error})")
    return error == AX.kAXErrorSuccess


def paste(text: str) -> bool:
    """Paste text into the front app. False if it couldn't, and then the text is left on the clipboard."""
    pb = AppKit.NSPasteboard.generalPasteboard()
    previous = _snapshot_clipboard(pb) if config.RESTORE_CLIPBOARD else None
    copy_to_clipboard(text)
    time.sleep(0.05)
    # AXIsProcessTrusted is no help here: it's true with "Choose Apps", where Cmd+V is dropped without an error.
    if Quartz.CGPreflightPostEventAccess():
        _press_cmd_v()
    elif not _press_paste_menu():
        return False
    if previous is not None:
        # Give the target app time to read the clipboard before swapping it back.
        time.sleep(0.4)
        _restore_clipboard(pb, previous)
    return True


def frontmost_app_name() -> str:
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return str(app.localizedName()) if app else "unknown app"
