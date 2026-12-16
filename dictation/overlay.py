"""Floating status island at the bottom centre of the screen.

States: listening (red dot + live mic level bars), transcribing / cleaning up (pulsing dots), done (brief tick),
error (brief warning). It never takes focus or clicks, so the paste still lands in the app you were using.
All methods must run on the main thread.
"""

import AppKit
import objc
from Foundation import NSMakeRect, NSTimer

WIDTH, HEIGHT, BOTTOM_MARGIN = 190, 36, 72
N_BARS = 12


def _text_width(text: str, size: float = 13) -> float:
    font = AppKit.NSFont.systemFontOfSize_weight_(size, AppKit.NSFontWeightMedium)
    s = AppKit.NSAttributedString.alloc().initWithString_attributes_(text, {AppKit.NSFontAttributeName: font})
    return s.size().width


def _width_for(state: str, label: str) -> float:
    """Pill width that fits the content: icon area per state, plus the label, plus side padding."""
    icon = {"listening": 22 + N_BARS * 6, "busy": 42, "done": 22, "error": 22}.get(state, 0)
    text = _text_width(label) if label else 0
    return 16 + icon + text + 18


def _draw_text(text: str, x: float, h: float, color, size: float) -> None:
    attrs = {
        AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(size, AppKit.NSFontWeightMedium),
        AppKit.NSForegroundColorAttributeName: color,
    }
    s = AppKit.NSAttributedString.alloc().initWithString_attributes_(text, attrs)
    s.drawAtPoint_((x, (h - s.size().height) / 2))


class _IslandView(AppKit.NSView):
    def initWithFrame_(self, frame):
        self = objc.super(_IslandView, self).initWithFrame_(frame)  # noqa: PLW0642 - PyObjC init pattern
        if self is None:
            return None
        self.state = "hidden"
        self.label = ""
        self.levels = [0.0] * N_BARS
        self.tick = 0
        return self

    def isFlipped(self):
        return False

    def drawRect_(self, _rect):
        bounds = self.bounds()
        h = bounds.size.height
        AppKit.NSColor.colorWithCalibratedWhite_alpha_(0.08, 0.92).set()
        AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(bounds, h / 2, h / 2).fill()

        x = 16.0
        if self.state == "listening":
            AppKit.NSColor.systemRedColor().set()
            AppKit.NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x, h / 2 - 5, 10, 10)).fill()
            x += 22
            AppKit.NSColor.whiteColor().set()
            for i, level in enumerate(self.levels):
                bar_h = max(3.0, min(h - 14, 3 + level * (h - 14)))
                rect = NSMakeRect(x + i * 6, (h - bar_h) / 2, 3, bar_h)
                AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, 1.5, 1.5).fill()
            x += N_BARS * 6 + 8
        elif self.state == "busy":
            for i in range(3):
                alpha = 0.35 + 0.65 * (1.0 if (self.tick // 3) % 3 == i else 0.0)
                AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, alpha).set()
                AppKit.NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x + i * 11, h / 2 - 3.5, 7, 7)).fill()
            x += 42
        elif self.state in ("done", "error"):
            symbol = "✓" if self.state == "done" else "⚠︎"
            color = AppKit.NSColor.systemGreenColor() if self.state == "done" else AppKit.NSColor.systemOrangeColor()
            _draw_text(symbol, x, h, color, 15)
            x += 22

        if self.label:
            _draw_text(self.label, x, h, AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.9), 13)


class Island:
    def __init__(self, level_source=None) -> None:
        """`level_source` is a callable returning the current mic level 0..1, polled while listening."""
        self._level_source = level_source
        self._view = _IslandView.alloc().initWithFrame_(NSMakeRect(0, 0, WIDTH, HEIGHT))
        self._panel = self._make_panel()
        self._timer = None
        self._hide_at_tick = None

    def _make_panel(self):
        panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, WIDTH, HEIGHT),
            AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        panel.setReleasedWhenClosed_(False)
        panel.setLevel_(AppKit.NSStatusWindowLevel)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setIgnoresMouseEvents_(True)
        panel.setHidesOnDeactivate_(False)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
            | AppKit.NSWindowCollectionBehaviorIgnoresCycle
        )
        panel.setContentView_(self._view)
        return panel

    # ---- public API (main thread) ----
    def listening(self) -> None:
        self._view.levels = [0.0] * N_BARS
        self._show("listening", "")

    def busy(self, label: str) -> None:
        self._show("busy", label)

    def done(self, label: str = "Pasted") -> None:
        self._show("done", label, hide_after=0.8)

    def error(self, label: str) -> None:
        self._show("error", label, hide_after=2.5)

    def hide(self) -> None:
        self._view.state = "hidden"
        self._stop_timer()
        self._panel.orderOut_(None)

    # ---- internals ----
    def _show(self, state: str, label: str, hide_after: float | None = None) -> None:
        self._view.state, self._view.label = state, label
        self._order_front(_width_for(state, label))
        if not self._panel.isOnActiveSpace():
            # "Join all Spaces" only covers the desktops that existed when the window joined them. On a desktop made
            # later, the island is shown on another desktop and you never see it. A new window joins them all.
            print("Island was not on the current desktop; rebuilding it.")
            self._panel.orderOut_(None)
            self._panel.close()
            self._panel = self._make_panel()
            self._order_front(_width_for(state, label))
        self._hide_at_tick = None if hide_after is None else self._view.tick + int(hide_after / 0.05)
        self._view.setNeedsDisplay_(True)
        if self._timer is None:
            self._timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.05, True, self._on_tick)

    def _order_front(self, width: float) -> None:
        self._panel.setContentSize_((width, HEIGHT))
        self._view.setFrame_(NSMakeRect(0, 0, width, HEIGHT))
        self._place()
        self._panel.orderFrontRegardless()

    def _place(self) -> None:
        # The screen with the mouse is a good proxy for the one you are working on.
        mouse = AppKit.NSEvent.mouseLocation()
        screen = next(
            (s for s in AppKit.NSScreen.screens() if AppKit.NSPointInRect(mouse, s.frame())),
            AppKit.NSScreen.mainScreen(),
        )
        visible = screen.visibleFrame()
        x = visible.origin.x + (visible.size.width - self._panel.frame().size.width) / 2
        self._panel.setFrameOrigin_((x, visible.origin.y + BOTTOM_MARGIN))

    def _on_tick(self, _timer) -> None:
        view = self._view
        view.tick += 1
        if view.state == "listening" and self._level_source is not None:
            view.levels = view.levels[1:] + [self._level_source()]
        if self._hide_at_tick is not None and view.tick >= self._hide_at_tick:
            self.hide()
            return
        view.setNeedsDisplay_(True)

    def _stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
