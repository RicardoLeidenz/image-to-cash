"""Screenshots of the Fakturama window, and pixel <-> point conversion.

Screenshots are in pixels; mouse events are in points. On a Retina display
one point is usually 2 pixels, but we never assume that: the scale is
measured from each screenshot (image width in pixels / window width in points).
"""
import os
import subprocess
import tempfile
from dataclasses import dataclass

import Quartz

from driver.app import running_app


# Where screenshots go; run.py points this at runs/<timestamp>/ so every
# screenshot of a run is kept next to its log.
OUT_DIR = None
_counter = 0


@dataclass
class Shot:
    """One screenshot of a window, plus what is needed to map it back to the screen."""
    path: str          # PNG file
    win_x: float       # window left edge, screen points
    win_y: float       # window top edge, screen points
    scale: float       # pixels per point, measured
    width_px: int
    height_px: int

    def to_screen(self, px, py):
        """Convert a pixel position in this screenshot to a screen point."""
        return self.win_x + px / self.scale, self.win_y + py / self.scale


def _window_info(title_contains=None):
    """Find Fakturama's on-screen windows via CoreGraphics. Largest first."""
    pid = running_app().processIdentifier()
    infos = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
        Quartz.kCGNullWindowID,
    )
    wins = []
    for info in infos:
        if info.get("kCGWindowOwnerPID") != pid or info.get("kCGWindowLayer", 0) != 0:
            continue
        name = info.get("kCGWindowName") or ""
        if title_contains and title_contains.lower() not in name.lower():
            continue
        b = info["kCGWindowBounds"]
        wins.append((b["Width"] * b["Height"], info))
    wins.sort(key=lambda t: t[0], reverse=True)
    return [info for _, info in wins]


def window_bounds():
    """Screen bounds (points) of every on-screen Fakturama window."""
    return [w["kCGWindowBounds"] for w in _window_info()]


def capture(title_contains=None, out_dir=None, name="shot"):
    """Screenshot the screen area covered by Fakturama's windows (main window
    plus any open dialog, or only those whose title matches).

    The area is the union of the windows' bounds, captured as a screen region.
    Capturing one window by id is not enough: an open dialog that sticks out
    past the main window is included in that image, which then no longer
    matches the window's bounds, and every position conversion would be off.
    Fakturama is frontmost, so nothing else covers the area.
    Uses the built-in `screencapture` tool; needs Screen Recording permission.
    """
    wins = _window_info(title_contains)
    if not wins:
        raise RuntimeError(f"No Fakturama window found (title filter: {title_contains!r})")
    bounds = [w["kCGWindowBounds"] for w in wins]
    x0 = min(b["X"] for b in bounds)
    y0 = min(b["Y"] for b in bounds)
    x1 = max(b["X"] + b["Width"] for b in bounds)
    y1 = max(b["Y"] + b["Height"] for b in bounds)
    global _counter
    _counter += 1
    out_dir = out_dir or OUT_DIR or tempfile.mkdtemp(prefix="fakt-")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{_counter:03d}_{name}.png")
    # -x: no sound, -R: this screen rectangle, in points
    region = f"{x0:g},{y0:g},{x1 - x0:g},{y1 - y0:g}"
    subprocess.run(["screencapture", "-x", f"-R{region}", path], check=True)

    img = Quartz.CGImageSourceCreateImageAtIndex(
        Quartz.CGImageSourceCreateWithURL(Quartz.CFURLCreateWithFileSystemPath(None, path, 0, False), None), 0, None
    )
    w_px, h_px = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    scale = w_px / (x1 - x0)
    return Shot(path, x0, y0, scale, w_px, h_px)
