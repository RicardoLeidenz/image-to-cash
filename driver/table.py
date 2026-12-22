"""Read the result list of a selection dialog ("Select the address", "Select a product").

The list is not exposed to accessibility, and OCR of the whole dialog misses
short values ("sd", "ZIP"). So it is read in two passes:
  1. OCR the dialog to find the header row and one anchor text per row
     (the long ID in the first column always reads well);
  2. OCR each row as a thin strip enlarged 3x, which reads every cell.
Values are assigned to the column whose header they sit under (headers are
centred, so column borders are halfway between neighbouring header centres).
"""
import time
from dataclasses import dataclass

from driver import app, clipboard, input as inp, ocr_find, screen
from review import ManualReview


@dataclass
class Row:
    cells: dict          # column header -> text
    point: tuple         # screen point to click to select this row


def dialog(title, timeout=5.0):
    """The AX window of a dialog, waiting for it to open."""
    from driver.wait import wait_until

    win = wait_until(lambda: next((w for w in app.ax_get(app.ax_root(), "AXWindows") or []
                                   if app.ax_name(w) == title), None), timeout)
    if win is None:
        raise ManualReview(f"Dialog '{title}' did not open")
    return win


def focus_dialog(win):
    """Make the dialog the active window: click its title (found by accessibility).

    A click on an inactive window only activates it and is not passed on to
    the field under the mouse, so the dialog is activated first.
    """
    title = app.find_one(role="AXStaticText", name=app.ax_name(win), root=win)
    x, y, w, h = app.frame(title)
    inp.click(x + w / 2, y + h / 2)
    time.sleep(0.3)


def search(win, text):
    """Put text in the dialog's Search field (found via accessibility) and wait for the list."""
    focus_dialog(win)
    field = app.find_one(role="AXTextField", root=win)
    x, y, w, h = app.frame(field)       # position from accessibility, used once
    inp.click(x + w / 2, y + h / 2)
    time.sleep(0.2)
    clipboard.paste_replace(text)
    time.sleep(1.2)  # the list filters as you type; give it time to settle
    value = app.ax_get(field, "AXValue")
    if value != text:
        raise ManualReview(f"Search field shows {value!r}, expected {text!r}")


def _crop_of(win, shot):
    fx, fy, fw, fh = app.frame(win)
    return ((fx - shot.win_x) * shot.scale, (fy - shot.win_y) * shot.scale, fw * shot.scale, fh * shot.scale)


def separators(path, x0, x1, cy, hh):
    """x of the dark vertical lines between header cells: pixel columns that
    are dark over (almost) the whole height of the header text."""
    import cv2

    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    band = img[int(cy - 0.3 * hh):int(cy + 0.3 * hh), int(max(x0, 0)):int(min(x1, img.shape[1]))]
    dark = (band < 150).mean(axis=0) >= 0.9
    xs, out = [i for i, d in enumerate(dark) if d], []
    for i in xs:                       # one x per run of neighbouring dark columns
        if not out or i - out[-1][-1] > 2:
            out.append([i])
        else:
            out[-1].append(i)
    return [x0 + sum(run) / len(run) for run in out]


def _borders(xs, align, pad, seps=()):
    """Column borders: the separator line between two centred headers (cells
    are left-aligned under centred headers, so the midpoint can be wrong);
    else halfway. Left-aligned headers: just left of the next header."""
    if align == "left":
        return [x - pad for x in xs[1:]]
    out = []
    for a, b in zip(xs, xs[1:]):
        between = [x for x in seps if a < x < b]
        out.append(between[0] if len(between) == 1 else (a + b) / 2)
    return out


def _assign(texts, centres, align="centre", seps=()):
    """Map OCR texts of one row to columns. A text spanning two columns is split into words."""
    names = [n for n, _ in centres]
    xs = [x for _, x in centres]
    pad = (sorted(t.h for t in texts)[len(texts) // 2] / 2) if texts else 0
    borders = _borders(xs, align, pad, seps)

    def column_at(x):
        for name, border in zip(names, borders):
            if x < border:
                return name
        return names[-1]

    cells = {}
    lines = [t for t in texts if not t.is_word]
    words = [t for t in texts if t.is_word]
    for line in sorted(lines, key=lambda t: t.x):
        first, last = column_at(line.x + line.h * 0.3), column_at(line.right - line.h * 0.3)
        if first == last:
            cells.setdefault(first, []).append(line.text.strip())
        else:  # crosses a border: use the words that lie inside this line instead
            inside = [w for w in sorted(words, key=lambda t: t.x)
                      if line.x - 2 <= w.cx <= line.right + 2 and abs(w.cy - line.cy) < line.h / 2]
            for w in inside:
                cells.setdefault(column_at(w.cx), []).append(w.text.strip())
            if not inside:  # one word touching a divider ("Hoffmann", 2026-12-21): its centre decides
                cells.setdefault(column_at(line.cx), []).append(line.text.strip())
    return {k: " ".join(v) for k, v in cells.items()}


JUNK = {"_", "|", "J", "I", "l", "]", "["}


def same_token(ocr, expected):
    """OCR token equals expected, ignoring column-separator debris at its ends
    ('Company[', '|ZIP', 'JCompany')."""
    import re

    core = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9.]+$", "", ocr.strip())   # separator debris at the ends
    return core == expected or core[1:] == expected        # or one stray letter ('JCompany')


def header_centres(strip, expected, align="centre"):
    """Centre x of each expected column header in an OCR'd header strip.

    Neighbouring headers often merge into one OCR line, and column separators
    read as '|', '_' or 'J'. So the strip is cut into words, and each expected
    header is found as a run of consecutive words; longer names first, so
    "First Name" claims its "Name" before the "Name" column is looked for.
    """
    tokens = [t for t in strip if t.is_word or " " not in t.text.strip()]
    tokens = sorted((t for t in tokens if t.text.strip() not in JUNK), key=lambda t: t.x)
    used, centres = set(), {}
    for name in sorted(expected, key=lambda n: -len(n.split())):
        parts = name.split()
        hits = []
        for i in range(len(tokens) - len(parts) + 1):
            run = tokens[i:i + len(parts)]
            if all(same_token(t.text, p) for t, p in zip(run, parts)) and not used & {id(t) for t in run}:
                hits.append(run)
        if len(hits) != 1:
            raise ManualReview(f"Column header '{name}' found {len(hits)} times in {[t.text for t in tokens]}")
        used |= {id(t) for t in hits[0]}
        run = hits[0]
        centres[name] = run[0].x if align == "left" else (run[0].x + run[-1].right) / 2
    return sorted(centres.items(), key=lambda c: c[1])


def read_rows(win, anchor_header, id_header, expected, align="centre"):
    """All visible rows of the dialog list as Row(cells, point)."""
    shot = screen.capture(name="dialog_list")
    crop = _crop_of(win, shot)
    full = ocr_find.read_upscaled(shot.path, crop, words=True)
    # column dividers read as debris on either side ("Company]|", 2026-12-21)
    anchors = [t for t in full if same_token(t.text, anchor_header) and not t.is_word]
    if not anchors:   # only found inside a merged line: use the word
        anchors = [t for t in full if same_token(t.text, anchor_header) and t.is_word]
    if len(anchors) != 1:
        raise ManualReview(f"Dialog list header '{anchor_header}' found {len(anchors)} times")
    header = anchors[0]

    # 1) all headers, from a 3x strip of the header row; their own boxes are precise
    # +-0.6 row: row 1 sits right under the header and must stay out of the strip
    box = (crop[0], header.cy - 0.6 * header.h, crop[2], 1.2 * header.h)
    try:
        strip = ocr_find.read_upscaled(shot.path, box, 3, words=True)
        centres = header_centres(strip, expected, align)
    except ManualReview:   # one misread ("Companv"): the 2x read usually gets it
        strip = ocr_find.read_upscaled(shot.path, box, 2, words=True)
        centres = header_centres(strip, expected, align)
    hdr_tokens = [t for t in strip if same_token(t.text, anchor_header.split()[0])]
    hh = min(t.h for t in hdr_tokens) if hdr_tokens else header.h      # text height in this list
    header_cy = hdr_tokens[0].cy if hdr_tokens else header.cy
    names = [n for n, _ in centres]
    xs = [x for _, x in centres]
    i = names.index(id_header)
    width = (xs[i + 1] - xs[i]) if i + 1 < len(xs) else (xs[i] - xs[i - 1])
    if align == "left":   # column runs from its header's left edge to the next header
        id_left, id_x = xs[i] - hh / 2, xs[i] + width / 2
    else:                 # header centred over its column
        id_left, id_x = xs[i] - width / 2, xs[i]

    # 2) one anchor per row: a narrow 3x strip of the ID column below the header
    #    (starts at the header text's bottom: row 1 can sit right under it)
    col = (id_left, header_cy + 0.5 * hh, width, crop[1] + crop[3] - header_cy - 0.5 * hh)
    ids = sorted((t for t in ocr_find.read_upscaled(shot.path, col, 3)
                  if not same_token(t.text, id_header) and t.cy > header_cy + 0.6 * hh), key=lambda t: t.cy)
    rows = []
    for t in ids:
        if not rows or t.cy - rows[-1] > 0.6 * hh:
            rows.append(t.cy)

    seps = separators(shot.path, crop[0], crop[0] + crop[2], header_cy, hh)

    # 3) read each row as a 3x strip
    out = []
    for cy in rows:
        texts = ocr_find.read_upscaled(shot.path, (crop[0], cy - 0.7 * hh, crop[2], 1.4 * hh), 3, words=True)
        out.append(Row(_assign(texts, centres, align, seps), shot.to_screen(id_x, cy)))
    return out


def choose(win, row):
    """Select a row and press OK (by name); the dialog must close."""
    from driver.wait import wait_until

    inp.click(*row.point)
    time.sleep(0.5)
    # a real click on OK: AXPress closes the dialog without applying the row
    x, y, w, h = app.frame(app.find_one(role="AXButton", name="OK", root=win))
    inp.click(x + w / 2, y + h / 2)
    title = app.ax_name(win)
    if not wait_until(lambda: title not in app.window_titles(), 5):
        raise ManualReview(f"Dialog '{title}' did not close after OK")


def cancel(win):
    from driver.wait import wait_until

    title = app.ax_name(win)
    app.press(app.find_one(role="AXButton", name="Cancel", root=win))
    if not wait_until(lambda: title not in app.window_titles(), 5):
        raise ManualReview(f"Dialog '{title}' did not close after Cancel")
