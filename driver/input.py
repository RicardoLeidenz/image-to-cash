"""Mouse and keyboard, sent as Quartz events.

Every action first checks that Fakturama is the frontmost app, so a stray
keystroke can never land in another program.
"""
import time

import Quartz

from driver import app

# Virtual key codes (US layout, independent of the typed text)
KEY = {"a": 0, "c": 8, "v": 9, "w": 13, "return": 36, "tab": 48, "escape": 53, "delete": 51}


def _guard():
    if not app.is_frontmost():
        app.activate()


def _inside_fakturama(x, y):
    """Safety net: a click must land in one of Fakturama's own windows (main
    window or an open dialog). A position computed outside them (e.g. a grid
    column cut off at a narrow window's edge) would otherwise click whatever
    is behind, such as the desktop. Stop instead."""
    from driver.screen import window_bounds
    from review import ManualReview

    for b in window_bounds():
        if b["X"] + 2 <= x <= b["X"] + b["Width"] - 2 and b["Y"] + 2 <= y <= b["Y"] + b["Height"] - 2:
            return
    raise ManualReview(f"Refusing to click at ({x:.0f}, {y:.0f}): outside every Fakturama window")


def _mouse(kind, x, y, clicks=1):
    ev = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), Quartz.kCGMouseButtonLeft)
    Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, clicks)
    # no modifier keys: otherwise a Cmd from an earlier Cmd+V can ride along and
    # turn this into a Cmd-click (NatTable then toggles the row instead of selecting it)
    Quartz.CGEventSetFlags(ev, 0)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)


def move(x, y):
    _guard()
    _inside_fakturama(x, y)
    _mouse(Quartz.kCGEventMouseMoved, x, y)


def click(x, y):
    """Move, pause, press, hold briefly, release. NatTable lists in dialogs
    ignore a click whose press and release arrive at the same instant."""
    _guard()
    _inside_fakturama(x, y)
    _mouse(Quartz.kCGEventMouseMoved, x, y)
    time.sleep(0.1)
    _mouse(Quartz.kCGEventLeftMouseDown, x, y, 1)
    time.sleep(0.08)
    _mouse(Quartz.kCGEventLeftMouseUp, x, y, 1)


def double_click(x, y):
    _guard()
    _inside_fakturama(x, y)
    _mouse(Quartz.kCGEventMouseMoved, x, y)
    time.sleep(0.1)
    for n in (1, 2):
        _mouse(Quartz.kCGEventLeftMouseDown, x, y, n)
        time.sleep(0.05)
        _mouse(Quartz.kCGEventLeftMouseUp, x, y, n)
        time.sleep(0.05)


def key(name, cmd=False, shift=False):
    """Press one key, optionally with Cmd and/or Shift."""
    _guard()
    flags = 0
    if cmd:
        flags |= Quartz.kCGEventFlagMaskCommand
    if shift:
        flags |= Quartz.kCGEventFlagMaskShift
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(None, KEY[name], down)
        Quartz.CGEventSetFlags(ev, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
    time.sleep(0.03)


# US-layout virtual key codes for letters, digits and a few symbols.
_KEYCODES = dict(zip("asdfhgzxcv", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]))
_KEYCODES.update(dict(zip("bqweryt123465=97-80]ou[ip", [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26,
                                                        27, 28, 29, 30, 31, 32, 33, 34, 35])))
_KEYCODES.update({"l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46,
                  ".": 47, " ": 49})


def type_keys(text):
    """Type with real key codes (lower-case letters, digits, space, basic symbols).

    Native macOS menus ignore Unicode keystroke events but accept key codes,
    so this is used to type-select an entry in a long pop-up list.
    Menus jump by prefix, so typing stops at the first character without a
    key code ("MwSt. 19%" types "mwst. 19"); the caller reads the result back.
    """
    _guard()
    for ch in text.lower():
        if ch not in _KEYCODES:
            break
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(None, _KEYCODES[ch], down)
            Quartz.CGEventSetFlags(ev, 0)       # no Shift/Cmd left over from earlier keys
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(0.06)


def type_text(text):
    """Type text as Unicode keystrokes.

    NOTE: Fakturama (Java/SWT) ignores these; use clipboard.paste_replace() for
    its fields. Kept for native dialogs that do accept them.
    """
    _guard()
    for ch in text:
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
            Quartz.CGEventKeyboardSetUnicodeString(ev, len(ch), ch)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(0.01)

