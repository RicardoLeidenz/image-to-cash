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


def capture(title_contains=None, out_dir=None, name="shot"):
    """Screenshot one Fakturama window (the largest, or the one whose title matches).

    Uses the built-in `screencapture` tool; needs Screen Recording permission.
    """
    wins = _window_info(title_contains)
    if not wins:
        raise RuntimeError(f"No Fakturama window found (title filter: {title_contains!r})")
    info = wins[0]
    global _counter
    _counter += 1
    out_dir = out_dir or OUT_DIR or tempfile.mkdtemp(prefix="fakt-")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{_counter:03d}_{name}.png")
    # -x: no sound, -o: no window shadow, -l: this window id only
    subprocess.run(["screencapture", "-x", "-o", f"-l{info['kCGWindowNumber']}", path], check=True)

    img = Quartz.CGImageSourceCreateImageAtIndex(
        Quartz.CGImageSourceCreateWithURL(Quartz.CFURLCreateWithFileSystemPath(None, path, 0, False), None), 0, None
    )
    w_px, h_px = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    b = info["kCGWindowBounds"]
    scale = w_px / b["Width"]
    return Shot(path, b["X"], b["Y"], scale, w_px, h_px)
