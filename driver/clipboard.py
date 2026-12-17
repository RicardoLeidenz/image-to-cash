"""Clipboard read-back, without trusting a stale clipboard.

Before each copy we put a unique marker on the clipboard. If the marker is
still there after Cmd+C, the copy failed, and we say so instead of returning
whatever happened to be on the clipboard.
The user's own clipboard is saved before a run and restored afterwards.
"""
import uuid

from AppKit import NSPasteboard, NSPasteboardTypeString

from driver import input as inp
from driver.wait import wait_until


def get():
    return NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)


def put(text):
    pb = NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(text, NSPasteboardTypeString)


def copy_selection(timeout=1.5):
    """Cmd+A, Cmd+C in the focused field; return its text, or None if the copy failed."""
    marker = f"__marker_{uuid.uuid4().hex}__"
    put(marker)
    inp.key("a", cmd=True)
    inp.key("c", cmd=True)
    if not wait_until(lambda: get() != marker, timeout):
        return None
    return get()


def paste_replace(text):
    """Replace the focused field's content with text: Cmd+A, then paste.

    Fakturama (Java/SWT) ignores synthetic Unicode keystrokes, so text is
    entered by paste. This also handles umlauts and any other character.
    """
    put(text)
    inp.key("a", cmd=True)
    inp.key("v", cmd=True)


class Preserved:
    """with Preserved(): ...  -> restores the user's clipboard text afterwards."""

    def __enter__(self):
        self.saved = get()
        return self

    def __exit__(self, *exc):
        if self.saved is not None:
            put(self.saved)
        return False
