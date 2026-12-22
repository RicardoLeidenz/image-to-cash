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


def snap_label(snap_name, name, near=None, tries=3, row_of=None):
    """Fresh screenshot + the label on it. OCR varies a little between
    screenshots (a label can merge with its field's text), so a label that is
    not found, or not clearly found, is looked for again on a new screenshot.

    row_of: for a tiny label (e.g. "at") the full-page OCR can miss: read it
    from the enlarged strip of that other label's row instead.
    """
    for attempt in range(1, tries + 1):
        shot, texts = snap(snap_name)
        try:
            if row_of is None:
                return shot, texts, label(texts, name, near=near)
            return shot, texts, label_in_row(shot, texts, name, row_of)
        except LookupError as e:
            log.warning("label %r: %s (try %d)", name, e, attempt)
        if near is not None and row_of is None:
            # a small label next to its anchor can be missed by the full-page
            # reads ("VAT" under "Consultant", 2026-12-21): read around the anchor enlarged
            try:
                ref = label(texts, near)
                box = (max(0, ref.x - 10 * ref.h), max(0, ref.y - 4 * ref.h), ref.w + 20 * ref.h, 9 * ref.h)
                texts = ocr_find.dedupe(texts + ocr_find.read_upscaled(shot.path, box, 2, words=True))
                return shot, texts, label(texts, name, near=near)
            except LookupError as e:
                log.warning("label %r near %r, enlarged read: %s (try %d)", name, near, e, attempt)
        time.sleep(0.5)
    raise ManualReview(f"Label {name!r} not found on screen after {tries} screenshots")


def label_in_row(shot, texts, name, row_of):
    """The label `name`, read from the enlarged strip of row_of's row."""
    anchor = label(texts, row_of)
    hits = ocr_find.dedupe([t for t in band(shot, anchor, words=True) if t.text.strip() == name])
    if len(hits) != 1:
        raise LookupError(f"Expected one {name!r} on the row of {row_of!r}, found {len(hits)}")
    return hits[0]


def _inside(t, ref):
    return ref.x <= t.cx <= ref.right and ref.y <= t.cy <= ref.bottom


def label(texts, name, near=None):
    """Exactly one label with this text, or raise (two would be ambiguous).

    A name starting with "~" matches by substring (for labels OCR reads
    inconsistently, e.g. "!editorPaymentPaymentcode!"); overlapping hits from
    the 1x and 2x reads count as one.

    Whole OCR lines are tried first; then words that start a line (a label
    merged with its field's text, "No. PO000002"); then any word. So "No."
    inside "Item No." is used only if nothing better matches.
    near: the name of another, unique label. When the text appears more than
    once (e.g. "VAT" as field label, grid header and total), take the one
    closest to `near`; it must be clearly closer than the others.
    """
    if name.startswith("~"):
        hits = []   # words first: a word's box is the label alone, not label + field text
        words = ocr_find.find([t for t in texts if t.is_word], name[1:], exact=False)
        for t in words or ocr_find.find([t for t in texts if not t.is_word], name[1:], exact=False):
            if not any(abs(k.cx - t.cx) < max(k.w, t.w) / 2 and abs(k.cy - t.cy) < max(k.h, t.h) / 2 for k in hits):
                hits.append(t)
        if len(hits) != 1:
            raise LookupError(f"Label containing {name[1:]!r}: found {len(hits)}")
        return hits[0]
    lines = [t for t in texts if not t.is_word]
    words = [t for t in texts if t.is_word]
    # a label merged with its field's text ("No. PO000002") is the first word of
    # its line; "No." at the end of "Item No." is not a label
    first_words = [w for w in words
                   if any(abs(l.x - w.x) < w.h / 2 and abs(l.cy - w.cy) < w.h / 2 for l in lines)]
    pool = lines if ocr_find.find(lines, name) else (first_words if ocr_find.find(first_words, name) else words)
    if not ocr_find.find(pool, name):
        pool = ocr_find.find_phrase(texts, name)     # label merged with the field's text
    if near is not None:   # lines and words compete; the one nearest `near` wins
        pool = ocr_find.dedupe(ocr_find.find(texts, name) + ocr_find.find_phrase(texts, name))
    hits = ocr_find.find(pool, name)
    if near is None:
        return ocr_find.find_one(pool, name)
    if len(hits) <= 1:
        hit = ocr_find.find_one(pool, name)
        try:
            ref = label(texts, near)
        except LookupError:
            return hit     # the anchor only ranks several hits; one hit stands alone
        if _inside(hit, ref):
            raise LookupError(f"The only '{name}' found is part of '{near}'")
        return hit
    ref = label(texts, near)
    # The label is never part of its anchor ("Total" inside "Total Net").
    hits = [t for t in hits if not _inside(t, ref)]
    # Two hits on one row: the label is the left one, the other is the
    # field's own value (the Product's VAT pop-up shows "VAT 19%" right of
    # its "VAT" label). A label always comes before its field.
    hits = [t for t in hits
            if not any(o is not t and abs(o.cy - t.cy) < max(o.h, t.h) / 2 and o.x < t.x for o in hits)]
    if not hits:
        raise LookupError(f"'{name}' near '{near}': no candidate left")
    if len(hits) == 1:
        return hits[0]
    by_distance = sorted(hits, key=lambda t: (t.cx - ref.cx) ** 2 + (t.cy - ref.cy) ** 2)
    d0 = (by_distance[0].cx - ref.cx) ** 2 + (by_distance[0].cy - ref.cy) ** 2
    d1 = (by_distance[1].cx - ref.cx) ** 2 + (by_distance[1].cy - ref.cy) ** 2
    if d1 < 4 * d0:   # second candidate is not clearly further away
        raise LookupError(f"'{name}' appears {len(hits)} times and none is clearly nearest to '{near}'")
    return by_distance[0]


def band(shot, anchor, rows=1.0, x_from=None, x_to=None, words=False):
    """Enlarged OCR of the horizontal strip around anchor's row (small text reads better).
    words: also return single words (a label merged with its field's text is split again)."""
    x0 = anchor.right if x_from is None else x_from
    x1 = shot.width_px if x_to is None else x_to
    pad = anchor.h * rows
    return ocr_find.read_upscaled(shot.path, (x0, anchor.y - pad, x1 - x0, anchor.h + 2 * pad), 2, words=words)


def field_point(shot, lbl):
    """A point inside the input to the right of a label (a little past the label's end)."""
    return shot.to_screen(lbl.right + 3 * lbl.h, lbl.cy)


def read_field(point):
    inp.click(*point)
    time.sleep(0.2)
    return clipboard.copy_selection()


def _go(point, tabs):
    """Click the field at point, then Tab forward `tabs` times (for a second field
    that shares one label, e.g. "First Name Last Name" or "ZIP - City")."""
    inp.click(*point)
    time.sleep(0.2)
    for _ in range(tabs):
        inp.key("tab")
        time.sleep(0.15)


def set_text(label_name, value, same=None, what=None, tabs=0, multiline=False, near=None, row_of=None):
    """Set the text field right of label_name to value; verify by reading it back.

    same(read_back, value) decides equality (default: exact text).
    tabs: the field is that many Tab presses after the one right of the label.
    multiline: a multi-line box (Tab would insert a tab character), so the
    field is left with a click on its label instead of Tab.
    """
    same = same or (lambda got, want: got == want)
    what = what or label_name
    got = None
    for attempt in range(1, TRIES + 1):
        shot, texts, lbl = snap_label(f"set_{label_name}", label_name, near, row_of=row_of)
        point = field_point(shot, lbl)
        _go(point, tabs)
        clipboard.paste_replace(value)
        if multiline:              # leave the field so Fakturama takes the value
            inp.click(*shot.to_screen(lbl.cx, lbl.cy))
        else:
            inp.key("tab")
        time.sleep(0.3)
        _go(point, tabs)
        got = clipboard.copy_selection()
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


def set_date(label_name, d: date, what=None, near=None, row_of=None):
    return set_text(label_name, fakturama_date(d), same=lambda got, _: parse_fakturama_date(got) == d,
                    what=what or label_name, near=near, row_of=row_of)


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
        shot, texts, anchor = snap_label(f"popup_{anchor_name}", anchor_name, near)
        row = band(shot, anchor)
        found = [t for t in row if _option_text(t.text) in options]
        if len(found) > 1:
            raise ManualReview(f"{what}: more than one option text on the row: {[t.text for t in row]}")
        if found:
            current = _option_text(found[0].text)
            if current == wanted:
                log.info("%s = %r (read back)", what, wanted)
                return
            target = found[0]
            inp.click(*shot.to_screen(target.cx, target.cy))
        else:
            # empty or unreadable value (e.g. '---'): open the pop-up just right of its label
            current = "(unreadable)"
            target = anchor
            inp.click(*field_point(shot, anchor))
        time.sleep(0.6)
        shot2 = screen.capture(name=f"popup_{anchor_name}_open")
        # the open menu is drawn around the pop-up: look only in that area
        x0 = target.x - 4 * anchor.h if found else anchor.right
        area = ocr_find.read_upscaled(
            shot2.path, (x0, target.y - 12 * anchor.h, 30 * anchor.h, 24 * anchor.h), 2)
        hits = [t for t in area if _option_text(t.text) == wanted]
        if len(hits) != 1:
            inp.key("escape")
            raise ManualReview(f"{what}: option {wanted!r} not found once in the open list {[t.text for t in area]}")
        inp.click(*shot2.to_screen(hits[0].cx, hits[0].cy))
        time.sleep(0.5)
        log.info("%s: chose %r (was %r), verifying", what, wanted, current)
    raise ManualReview(f"{what}: could not select {wanted!r}; still shows {current!r}")


def choose_popup_by_typing(anchor_name, current_hint, wanted, what=None, near=None):
    """For long native pop-up lists (e.g. Country): open the pop-up, type the
    wanted entry's name (the menu jumps to it), press Return, then read the
    pop-up back by OCR. current_hint: text the pop-up may show now (it is
    found as the text right of the anchor on its row)."""
    what = what or anchor_name
    for attempt in range(1, TRIES + 1):
        shot, texts, anchor = snap_label(f"popup_{anchor_name}", anchor_name, near)
        row = band(shot, anchor)
        if any(ocr_find.norm(t.text) == ocr_find.norm(wanted) for t in row):
            log.info("%s = %r (read back)", what, wanted)
            return
        if row:   # the left-most text on the row, right of the label: the pop-up
            log.info("%s: shows %r, choosing %r by typing", what, row[0].text, wanted)
            inp.click(*shot.to_screen(row[0].cx, row[0].cy))
        else:     # empty pop-up: open it just right of its label
            log.info("%s: empty, choosing %r by typing", what, wanted)
            inp.click(*field_point(shot, anchor))
        time.sleep(0.7)
        inp.type_keys(wanted)
        time.sleep(0.4)
        inp.key("return")
        time.sleep(0.5)
    raise ManualReview(f"{what}: could not select {wanted!r}")


# ---- tabs ----------------------------------------------------------------

# Fakturama's own notice when a document of a returning customer is opened
# ("<company> has already ordered 1 times in the past. Last time: ...").
# It blocks the editor until OK is pressed (found 2026-12-21, order-2).
KNOWN_NOTICES = ("has already ordered",)


def _dismiss_notice():
    """If an 'Information' window is open: a known notice is logged and closed
    with OK (True); any other one is not ours to answer (ManualReview)."""
    win = next((w for w in app.ax_get(app.ax_root(), "AXWindows") or []
                if app.ax_name(w) == "Information"), None)
    if win is None:
        return False
    text = " | ".join(app.ax_get(e, "AXValue") or "" for e in app.find(role="AXStaticText", root=win)
                      if app.ax_get(e, "AXValue") not in (None, "", "Information"))
    if not any(k in text for k in KNOWN_NOTICES):
        raise ManualReview(f"Unexpected 'Information' window: {text!r}")
    log.info("Fakturama notice (closed with OK): %r", text.replace("\n", " / "))
    app.press(app.find_one(role="AXButton", name="OK", root=win))
    time.sleep(0.8)
    if "Information" in app.window_titles():
        raise ManualReview("The 'Information' notice did not close after OK")
    return True


def wait_for_tab(contains, timeout=8.0):
    """Wait until an editor tab whose title contains `contains` exists (read via
    accessibility). A known Fakturama notice that blocks the editor is closed."""
    from driver.wait import wait_until

    def ready():
        _dismiss_notice()
        return next((t for t in app.tab_titles() if contains in t), None)

    title = wait_until(ready, timeout)
    if not title:
        raise ManualReview(f"Tab '{contains}' did not appear; open tabs: {app.tab_titles()}")
    return title


def find_tab(contains):
    """The one editor tab (AX element) with this title, else containing it.
    An AX element (e.g. kept from an earlier step) is returned as it is."""
    if not isinstance(contains, str):
        return contains
    all_tabs = app.find(role="AXRadioButton")
    tabs = [t for t in all_tabs if app.ax_name(t) == contains]                   # exact title,
    tabs = tabs or [t for t in all_tabs if app.ax_name(t).lstrip("*") == contains]  # or unsaved (*),
    tabs = tabs or [t for t in all_tabs if contains in app.ax_name(t)]            # or containing it
    if len(tabs) != 1:
        raise ManualReview(f"Expected one tab containing {contains!r}, open tabs: {app.tab_titles()}")
    return tabs[0]


def show_tab(contains):
    """Bring an editor tab to the front: a title, or a tab's AX element.
    AXPress on SWT tabs does nothing, so click the tab's AX frame; read back
    = the tab reports itself selected (AXValue 1)."""
    tabs = [find_tab(contains)]
    x, y, w, h = app.frame(tabs[0])
    inp.click(x + w / 2, y + h / 2)
    time.sleep(0.6)
    if app.ax_get(tabs[0], "AXValue") != 1:
        raise ManualReview(f"Tab {app.ax_name(tabs[0])!r} did not come to the front")
    log.info("tab %r in front", app.ax_name(tabs[0]))
    return tabs[0]


def close_tab(title):
    """Close a saved (not dirty) editor tab: bring it to the front, then Cmd+W
    (Fakturama's Close shortcut). Clicking the tab's x is unreliable because the
    selected tab widens. Read back: the tab is gone."""
    from driver.wait import wait_until

    if title not in app.tab_titles():
        log.info("tab %r is already closed", title)
        return
    show_tab(title)
    time.sleep(0.3)
    inp.key("w", cmd=True)
    if not wait_until(lambda: title not in app.tab_titles(), 3):
        raise ManualReview(f"Tab {title!r} did not close (unsaved changes?)")
    log.info("closed tab %r", title)
