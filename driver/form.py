"""Form fields in Fakturama editors, found by the OCR text of their labels.

Accessibility does not expose form fields in Fakturama 2.2.1, so a field is
"the input just right of its label". Every setter follows the plan's
loop: find -> act -> read back -> compare, up to 3 tries, then ManualReview.
"""
import logging
import time
from datetime import date, datetime

from driver import app, clipboard, input as inp, ocr_find, screen
from review import ManualReview

log = logging.getLogger("form")
TRIES = 3


def snap(name="form"):
    """Fresh screenshot + OCR. Positions are only valid for this screenshot.

    The screenshot is OCR'd twice, at normal size and enlarged 2x, and the
    results merged: small grey text reads better enlarged ("Document"), other
    text better at normal size ("Invoice addr."). A misread in one pass never
    matches a label, so merging is safe. Word boxes are included, so
    "Search: Search" also yields "Search:".
    """
    shot = screen.capture(name=name)
    texts = ocr_find.read(shot.path, words=True) + ocr_find.read_upscaled(shot.path, words=True)
    return shot, ocr_find.dedupe(texts)


def label(texts, name, near=None):
    """Exactly one label with this text, or raise (two would be ambiguous).

    Whole OCR lines are tried first; single words split out of longer lines
    (e.g. "No." inside "Item No.") only if no whole line matches.
    near: the name of another, unique label. When the text appears more than
    once (e.g. "VAT" as field label, grid header and total), take the one
    closest to `near`; it must be clearly closer than the others.
    """
    lines = [t for t in texts if not t.is_word]
    pool = lines if ocr_find.find(lines, name) else [t for t in texts if t.is_word]
    hits = ocr_find.find(pool, name)
    if near is None or len(hits) <= 1:
        return ocr_find.find_one(pool, name)
    ref = label(texts, near)
    by_distance = sorted(hits, key=lambda t: (t.cx - ref.cx) ** 2 + (t.cy - ref.cy) ** 2)
    d0 = (by_distance[0].cx - ref.cx) ** 2 + (by_distance[0].cy - ref.cy) ** 2
    d1 = (by_distance[1].cx - ref.cx) ** 2 + (by_distance[1].cy - ref.cy) ** 2
    if d1 < 4 * d0:   # second candidate is not clearly further away
        raise LookupError(f"'{name}' appears {len(hits)} times and none is clearly nearest to '{near}'")
    return by_distance[0]


def band(shot, anchor, rows=1.0, x_from=None, x_to=None):
    """Enlarged OCR of the horizontal strip around anchor's row (small text reads better)."""
    x0 = anchor.right if x_from is None else x_from
    x1 = shot.width_px if x_to is None else x_to
    pad = anchor.h * rows
    return ocr_find.read_upscaled(shot.path, (x0, anchor.y - pad, x1 - x0, anchor.h + 2 * pad), 2)


def field_point(shot, lbl):
    """A point inside the input to the right of a label (a little past the label's end)."""
    return shot.to_screen(lbl.right + 3 * lbl.h, lbl.cy)


def read_field(point):
    inp.click(*point)
    time.sleep(0.2)
    return clipboard.copy_selection()


def set_text(label_name, value, same=None, what=None):
    """Set the text field right of label_name to value; verify by reading it back.

    same(read_back, value) decides equality (default: exact text).
    """
    same = same or (lambda got, want: got == want)
    what = what or label_name
    got = None
    for attempt in range(1, TRIES + 1):
        shot, texts = snap(f"set_{label_name}")
        point = field_point(shot, label(texts, label_name))
        inp.click(*point)
        time.sleep(0.2)
        clipboard.paste_replace(value)
        inp.key("tab")             # leave the field so Fakturama takes the value
        time.sleep(0.3)
        got = read_field(point)
        if got is not None and same(got, value):
            log.info("%s = %r (read back %r)", what, value, got)
            return got
        log.warning("%s: wanted %r, read back %r (try %d)", what, value, got, attempt)
    raise ManualReview(f"{what}: could not set {value!r}; last read back {got!r}")


# ---- dates ---------------------------------------------------------------

def fakturama_date(d: date):
    """Fakturama's display format, e.g. 'Jul 14, 2026'."""
    return f"{d:%b} {d.day}, {d.year}"


def parse_fakturama_date(text):
    try:
        return datetime.strptime(text.strip(), "%b %d, %Y").date()
    except (ValueError, AttributeError):
        return None


def set_date(label_name, d: date, what=None):
    return set_text(label_name, fakturama_date(d), same=lambda got, _: parse_fakturama_date(got) == d,
                    what=what or label_name)


# ---- pop-up lists (native macOS menus) -------------------------------------

def _option_text(text):
    """Menu entry text without the check mark OCR reads as '✓' or 'v'."""
    t = text.strip()
    for mark in ("✓", "√", "v ", "V "):
        if t.startswith(mark):
            t = t[len(mark):].strip()
    return t


def choose_popup(anchor_name, options, wanted, what=None, near=None):
    """Choose `wanted` in the pop-up list on anchor_name's row, right of the anchor.

    The pop-up is found as the text on that row equal to one of `options`
    (its current value). Clicking opens a native menu; the wanted entry is
    found by OCR near the pop-up and clicked. Verified by reading the row again.
    """
    what = what or f"pop-up next to {anchor_name}"
    current = None
    for attempt in range(1, TRIES + 1):
        shot, texts = snap(f"popup_{anchor_name}")
        anchor = label(texts, anchor_name, near=near)
        row = band(shot, anchor)
        found = [t for t in row if _option_text(t.text) in options]
        if len(found) != 1:
            raise ManualReview(f"{what}: expected one of {options} on the row, found {[t.text for t in row]}")
        current = _option_text(found[0].text)
        if current == wanted:
            log.info("%s = %r (read back)", what, wanted)
            return
        inp.click(*shot.to_screen(found[0].cx, found[0].cy))
        time.sleep(0.6)
        shot2 = screen.capture(name=f"popup_{anchor_name}_open")
        # the open menu is drawn around the pop-up: look only in that area
        area = ocr_find.read_upscaled(
            shot2.path, (found[0].x - 4 * anchor.h, found[0].y - 12 * anchor.h, 30 * anchor.h, 24 * anchor.h), 2)
        hits = [t for t in area if _option_text(t.text) == wanted]
        if len(hits) != 1:
            inp.key("escape")
            raise ManualReview(f"{what}: option {wanted!r} not found once in the open list {[t.text for t in area]}")
        inp.click(*shot2.to_screen(hits[0].cx, hits[0].cy))
        time.sleep(0.5)
        log.info("%s: chose %r (was %r), verifying", what, wanted, current)
    raise ManualReview(f"{what}: could not select {wanted!r}; still shows {current!r}")


# ---- tabs ----------------------------------------------------------------

def wait_for_tab(contains, timeout=8.0):
    """Wait until an editor tab whose title contains `contains` exists (read via accessibility)."""
    from driver.wait import wait_until

    title = wait_until(lambda: next((t for t in app.tab_titles() if contains in t), None), timeout)
    if not title:
        raise ManualReview(f"Tab '{contains}' did not appear; open tabs: {app.tab_titles()}")
    return title
