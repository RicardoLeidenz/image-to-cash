"""Find Fakturama, bring it to the front, and read its accessibility (AX) tree.

On macOS the Accessibility API plays the role that Microsoft UI Automation
plays on Windows: it exposes buttons, tabs and windows by role and name.
In Fakturama 2.2.1 only the toolbar, side navigation, tabs and windows are
exposed; form fields and grid cells are not, so those are found with OCR
(see ocr_find.py).

Run directly to list what the AX tree shows:  python -m driver.app
"""
import time

from AppKit import NSWorkspace, NSApplicationActivateIgnoringOtherApps
from ApplicationServices import (
    AXIsProcessTrusted,
    AXUIElementCreateApplication,
    AXUIElementCopyAttributeValue,
    AXUIElementPerformAction,
    AXUIElementSetAttributeValue,
    AXValueCreate,
    kAXErrorSuccess,
    kAXValueCGPointType,
    kAXValueCGSizeType,
)

APP_NAME = "Fakturama"


class AppNotFound(Exception):
    pass


def running_app():
    """Return the NSRunningApplication for Fakturama, or raise AppNotFound."""
    for app in NSWorkspace.sharedWorkspace().runningApplications():
        if app.localizedName() and APP_NAME.lower() in app.localizedName().lower():
            return app
    raise AppNotFound(f"{APP_NAME} is not running. Start it and open the workspace first.")


def check_permissions():
    """The terminal running this code needs Accessibility permission."""
    if not AXIsProcessTrusted():
        raise PermissionError(
            "Accessibility permission missing: System Settings > Privacy & Security > "
            "Accessibility, then enable the app running this script (Terminal / VS Code)."
        )


def activate(timeout=3.0):
    """Bring Fakturama to the front and wait until it really is frontmost."""
    from ApplicationServices import AXUIElementSetAttributeValue

    app = running_app()
    import subprocess

    # Three ways to ask; newer macOS sometimes ignores a focus request from a
    # background process, while `open -a` (LaunchServices) is always allowed.
    attempts = [
        lambda: app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps),
        lambda: AXUIElementSetAttributeValue(ax_root(), "AXFrontmost", True),
        lambda: subprocess.run(["osascript", "-e", f'tell application id "{app.bundleIdentifier()}" to activate'],
                               check=False, capture_output=True),
        lambda: subprocess.run(["open", "-a", app.bundleURL().path()], check=False),
    ]
    for number, ask in enumerate(attempts):
        ask()
        # `open -a` goes through LaunchServices and can take several seconds
        deadline = time.time() + (timeout if number < len(attempts) - 1 else 8.0)
        while time.time() < deadline:
            if is_frontmost():
                return
            _spin_run_loop(0.05)
    front = NSWorkspace.sharedWorkspace().frontmostApplication()
    raise RuntimeError(
        f"{APP_NAME} could not be brought to the front ({front.localizedName() if front else '?'} is in front). "
        "macOS refuses while you are using another app: leave the Mac alone during a run. "
        "Nothing was typed into the other app."
    )


def _spin_run_loop(seconds):
    """Wait while letting macOS deliver pending events to this process.

    A plain time.sleep() never runs the event loop, so an activation request
    can sit undelivered until the script exits.
    """
    from Foundation import NSDate, NSRunLoop

    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))


def is_frontmost():
    front = NSWorkspace.sharedWorkspace().frontmostApplication()
    return bool(front and front.localizedName() and APP_NAME.lower() in front.localizedName().lower())


def ax_root():
    return AXUIElementCreateApplication(running_app().processIdentifier())


def ax_get(element, attribute):
    """Read one AX attribute; returns None if the element doesn't have it."""
    err, value = AXUIElementCopyAttributeValue(element, attribute, None)
    return value if err == kAXErrorSuccess else None


def ax_name(element):
    """The human-visible name: title, else description, else value."""
    for attr in ("AXTitle", "AXDescription", "AXValue"):
        value = ax_get(element, attr)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def walk(element=None, depth=0, max_depth=25):
    """Yield (depth, role, name, element) for every element in the tree."""
    if element is None:
        element = ax_root()
    yield depth, ax_get(element, "AXRole") or "", ax_name(element), element
    if depth >= max_depth:
        return
    for child in ax_get(element, "AXChildren") or []:
        yield from walk(child, depth + 1, max_depth)


def find(role=None, name=None, exact=True, root=None):
    """All elements matching a role and/or name. Never by index or position."""
    matches = []
    for _, r, n, el in walk(root):
        if role and r != role:
            continue
        if name is not None:
            if exact and n != name:
                continue
            if not exact and name.lower() not in n.lower():
                continue
        matches.append(el)
    return matches


def find_one(role=None, name=None, exact=True, root=None):
    """Exactly one match, otherwise raise: two matches is ambiguity, not a guess."""
    matches = find(role, name, exact, root)
    if len(matches) != 1:
        raise LookupError(f"Expected 1 element role={role!r} name={name!r}, found {len(matches)}")
    return matches[0]


def press(element):
    """Press a button through accessibility (no coordinates involved)."""
    err = AXUIElementPerformAction(element, "AXPress")
    if err != kAXErrorSuccess:
        raise RuntimeError(f"AXPress failed with error {err}")


def menu(*path):
    """Press a menu item by its names, e.g. menu("Data", "Documents"). No clicks, no coordinates."""
    menubar = ax_get(ax_root(), "AXMenuBar")
    element = menubar
    for depth, name in enumerate(path):
        role = "AXMenuBarItem" if depth == 0 else "AXMenuItem"
        matches = [c for c in _menu_children(element) if ax_get(c, "AXRole") == role and ax_name(c) == name]
        if len(matches) != 1:
            raise LookupError(f"Menu {' > '.join(path)}: found {len(matches)} items named {name!r}")
        element = matches[0]
    press(element)


def _menu_children(element):
    """Children of a menu bar item are inside an AXMenu; look through it."""
    out = []
    for child in ax_get(element, "AXChildren") or []:
        if ax_get(child, "AXRole") == "AXMenu":
            out.extend(ax_get(child, "AXChildren") or [])
        else:
            out.append(child)
    return out


def tab_titles():
    """Titles of the open editor tabs, e.g. ['Fakturama', '*New Order']."""
    return [ax_name(t) for t in find(role="AXRadioButton") if ax_name(t)]


def toolbar(name):
    """Press a toolbar button by its label, e.g. toolbar("Order")."""
    press(find_one(role="AXButton", name=name, root=main_window()))


def frame(element):
    """Element position and size in screen points, as (x, y, w, h)."""
    import Quartz  # noqa: F401  (registers the AXValue types)
    from ApplicationServices import AXValueGetValue, kAXValueCGPointType, kAXValueCGSizeType

    pos = ax_get(element, "AXPosition")
    size = ax_get(element, "AXSize")
    if pos is None or size is None:
        return None
    _, p = AXValueGetValue(pos, kAXValueCGPointType, None)
    _, s = AXValueGetValue(size, kAXValueCGSizeType, None)
    return (p.x, p.y, s.width, s.height)


def main_window():
    """Fakturama's main window (the one with the toolbar)."""
    windows = ax_get(ax_root(), "AXWindows") or []
    if not windows:
        raise RuntimeError("Fakturama has no open window")
    # The main window is the largest one; dialogs are smaller.
    return max(windows, key=lambda w: (frame(w) or (0, 0, 0, 0))[2] * (frame(w) or (0, 0, 0, 0))[3])


def fill_screen():
    """Make the main window as large as the screen's usable area (below the
    menu bar, beside the Dock), without macOS full-screen mode."""
    from AppKit import NSScreen

    screen = NSScreen.mainScreen()
    full, usable = screen.frame(), screen.visibleFrame()
    # AppKit measures from the bottom-left corner, accessibility from the top-left
    top = full.size.height - (usable.origin.y + usable.size.height)
    win = main_window()
    AXUIElementSetAttributeValue(win, "AXPosition", AXValueCreate(kAXValueCGPointType, (usable.origin.x, top)))
    AXUIElementSetAttributeValue(win, "AXSize", AXValueCreate(kAXValueCGSizeType, (usable.size.width, usable.size.height)))
    time.sleep(1.0)
    return frame(win)


def window_titles():
    return [ax_name(w) for w in ax_get(ax_root(), "AXWindows") or []]


if __name__ == "__main__":
    check_permissions()
    print("Windows:", window_titles())
    print("\nButtons and tabs found by name:")
    for depth, role, name, _ in walk():
        if role in ("AXButton", "AXRadioButton", "AXTab", "AXMenuButton") and name:
            print(f"  {'  ' * min(depth, 6)}{role:14} {name}")
