"""Mouse and keyboard, sent as Quartz events.

Every action first checks that Fakturama is the frontmost app, so a stray
keystroke can never land in another program.
"""
import time

import Quartz

from driver import app

# Virtual key codes (US layout, independent of the typed text)
KEY = {"a": 0, "c": 8, "v": 9, "return": 36, "tab": 48, "escape": 53, "delete": 51}


def _guard():
    if not app.is_frontmost():
        app.activate()


def _mouse(kind, x, y, clicks=1):
    ev = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), Quartz.kCGMouseButtonLeft)
    Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, clicks)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)


def move(x, y):
    _guard()
    _mouse(Quartz.kCGEventMouseMoved, x, y)


def click(x, y):
    _guard()
    _mouse(Quartz.kCGEventMouseMoved, x, y)
    time.sleep(0.05)
    _mouse(Quartz.kCGEventLeftMouseDown, x, y, 1)
    _mouse(Quartz.kCGEventLeftMouseUp, x, y, 1)


def double_click(x, y):
    _guard()
    _mouse(Quartz.kCGEventMouseMoved, x, y)
    time.sleep(0.05)
    _mouse(Quartz.kCGEventLeftMouseDown, x, y, 1)
    _mouse(Quartz.kCGEventLeftMouseUp, x, y, 1)
    _mouse(Quartz.kCGEventLeftMouseDown, x, y, 2)
    _mouse(Quartz.kCGEventLeftMouseUp, x, y, 2)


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

