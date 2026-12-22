"""Edit and read cells in Fakturama's item grid (an Eclipse NatTable).

The grid is invisible to accessibility, so it is found with OCR:
  1. find the column header by its text ("Qty.", "U.Price", ...)
  2. the column spans from that header to the next header on the same row
     (numbers are right-aligned, so a value does not sit under its header)
  3. rows are the OCR lines inside that span, below the header, top to bottom
A double-click opens the cell editor; the clipboard reads the value back.
Positions come from the screenshot just taken and are used once.
"""
import logging
import re
import time
from decimal import Decimal, InvalidOperation

from driver import clipboard, input as inp, ocr_find, screen

log = logging.getLogger("grid")

# a money cell: "$458.00", "-$12.50", "1,234.56" (exactly two decimals)
MONEY = r"-?\$?-?\d[\d,]*\.\d\d"


def grid_texts(shot):
    """OCR a screenshot for grid work: high contrast (selected rows stay readable)
    and word-level boxes (merged neighbouring cells are split again)."""
    import cv2

    plain = ocr_find.read(shot.path, words=True)
    texts = plain + ocr_find.read(shot.path, contrast=True, words=True)
    # a selected row can also be white on black: an inverted copy reads it
    inverted = shot.path.replace(".png", "_inverted.png")
    cv2.imwrite(inverted, 255 - cv2.imread(shot.path))
    texts += ocr_find.read(inverted, words=True)
    # the extra reads sometimes return garbage spanning several rows: keep one-line-high texts
    line_h = sorted(t.h for t in plain)[len(plain) // 2] if plain else 0
    texts = [t for t in texts if t.h <= 1.5 * line_h]
    return ocr_find.dedupe(texts)


def find_header(texts, header_name):
    """A grid column header. Names like "Discount", "VAT" and "Price" also occur
    elsewhere on the form, so in the order grid only texts on the row of "Qty." count."""
    hits = ocr_find.dedupe(ocr_find.find(texts, header_name))
    qty = ocr_find.find(texts, "Qty.")
    if len(qty) == 1:  # the order grid: prefer hits on the header row (the row of "Qty.")
        hits = [t for t in hits if abs(t.cy - qty[0].cy) < qty[0].h / 2] or hits
    on_row = hits  # other lists (Documents): the name must be unique on the page
    if len(on_row) > 1:  # a line and its own word: keep the line
        on_row = [t for t in on_row if not t.is_word] or on_row
    if len(on_row) != 1:
        raise LookupError(f"Grid header '{header_name}' found {len(on_row)} times on the header row")
    return on_row[0]


def column_span(texts, header_name):
    """(left, right, header) in pixels for the named column.

    The column runs from its header to the next header text on the same row.
    """
    header = find_header(texts, header_name)
    # separator debris ("|", "_") from the inverted read is not a header
    same_row = [t for t in texts if abs(t.cy - header.cy) < header.h / 2 and t.x > header.right
                and any(c.isalnum() for c in t.text)]
    right = min((t.x for t in same_row), default=header.right + 4 * header.w)
    return header.x, right, header


def column_cells(texts, header_name):
    """One OCR text per visible row in the column, top to bottom (row 1 first).

    Only texts that fit inside the column count, so a line that Vision merged
    across two columns is ignored (its single words are used instead).
    """
    left, right, header = column_span(texts, header_name)
    # a full line height of slack: a selected row's text can start ~15 px left
    # of its header (2026-12-21, "KBD-ERG..."); the neighbouring column's
    # right-aligned numbers still end well outside it
    pad = header.h
    inside = sorted(
        (t for t in texts if t.cy > header.bottom and t.x >= left - pad and t.right <= right + pad),
        key=lambda t: t.y,
    )
    rows = []
    for t in inside:  # a line and its own words sit on the same row: keep the longest
        if rows and abs(t.cy - rows[-1].cy) <= t.h / 2:
            if len(t.text) > len(rows[-1].text):
                rows[-1] = t
        else:
            rows.append(t)
    return rows, (left, right, header)


def line_count(texts, header_name="Item No."):
    """Number of filled order lines: rows under the header, stopping at the first gap
    (so text further down the form is not counted)."""
    cells, (_, _, header) = column_cells(texts, header_name)
    count, last_cy = 0, header.cy
    pitch = 1.4 * header.h
    for c in cells:
        if c.cy - last_cy > 1.6 * pitch:
            break
        if count:
            pitch = c.cy - last_cy
        count, last_cy = count + 1, c.cy
    return count


def cell_point(shot, texts, header_name, row):
    """Screen point (in points) at the centre of a cell. row is 1-based.

    x: centre of the column span. y: centre of that row's OCR text.
    Safety check: row 1 must sit directly under the header. If the first text
    found is further down, a row was unreadable and counting would hit the
    wrong row, so we stop instead of guessing.
    """
    cells, (left, right, header) = column_cells(texts, header_name)
    if row > len(cells):
        raise LookupError(f"Column '{header_name}' has {len(cells)} visible rows; row {row} not found")
    pitch = (cells[1].cy - cells[0].cy) if len(cells) > 1 else 1.4 * header.h
    if cells[0].cy - header.cy > 1.5 * pitch:
        raise LookupError(f"Column '{header_name}': row 1 not readable (first value is {cells[0].text!r} too far below header)")
    gaps = [b.cy - a.cy for a, b in zip(cells[: row], cells[1: row])]
    if any(g > 1.5 * pitch for g in gaps):
        raise LookupError(f"Column '{header_name}': a row above row {row} is not readable")
    cell = cells[row - 1]
    return shot.to_screen((left + right) / 2, cell.cy)


def cell_text(shot, texts, header_name, row, row_header="Item No.", shape=None):
    """OCR text of one cell, read from an enlarged crop of exactly that cell.
    The row's height comes from the row_header column (its cells are always
    filled), so a cell OCR skipped in the full-page read cannot shift rows.
    shape: a regex the text must match (e.g. a document number). When the 3x
    read does not, the crop is read at other sizes and the first read that
    does is used (2026-12-21: "PO000006" read as "9000000d" at 2x and 3x,
    correctly at 1x and 4x). Callers still compare the text with what they
    expect, so a wrong read can only stop the run."""
    left, right, header = column_span(texts, header_name)
    rows, _ = column_cells(texts, row_header)
    if row > len(rows):
        raise LookupError(f"Row {row} not found in column '{row_header}'")
    cy, h = rows[row - 1].cy, rows[row - 1].h
    import cv2

    img = cv2.imread(shot.path)
    x0, y0 = int(max(left - h / 2, 0)), int(max(cy - 0.8 * h, 0))
    cell = img[y0:int(cy + 0.8 * h), x0:int(right + h / 2)]
    if cell.mean() < 128:          # the selected row is white text on black: invert it
        cell = 255 - cell
    path = shot.path.replace(".png", f"_cell_{header_name.strip('.')}_{row}.png")
    cv2.imwrite(path, cell)
    first = None
    for factor in (3, 4, 2, 1) if shape else (3,):
        found = sorted(ocr_find.read_upscaled(path, None, factor), key=lambda t: t.x)
        text = " ".join(t.text for t in found).strip()
        if first is None:
            first = text
        # a missed neighbour header widens the crop into the next columns
        # (2026-12-21): the leftmost piece with the shape is this cell
        shaped = [t.text.strip() for t in found if shape and re.fullmatch(shape, t.text.strip())]
        if shaped:
            text = shaped[0]
        if shape is None or re.fullmatch(shape, text):
            if text != first:
                log.info("cell %s row %d: 3x read %r has the wrong shape, %dx read %r used",
                         header_name, row, first, factor, text)
            return text
    log.warning("cell %s row %d: no read has the expected shape; 3x read %r", header_name, row, first)
    return first


def to_decimal(text):
    """'$1,234.50' / 'USD 250' / '-10.00 %' / '3.00' -> Decimal. None if it is not one number."""
    import re

    if text is None:
        return None
    numbers = re.findall(r"-?\d[\d,]*(?:\.\d+)?", text)
    if len(numbers) != 1:
        return None
    try:
        return Decimal(numbers[0].replace(",", ""))
    except InvalidOperation:
        return None


def read_cell(point):
    """Open the cell editor, copy its value, cancel the editor. Returns text or None."""
    inp.double_click(*point)
    time.sleep(0.3)  # editor opening; the clipboard marker below proves it worked
    value = clipboard.copy_selection()
    inp.key("escape")
    return value


def write_cell(point, text):
    """Open the cell editor, replace its value, commit with Return."""
    inp.double_click(*point)
    time.sleep(0.3)
    clipboard.paste_replace(text)
    inp.key("return")


def set_and_verify(header_name, row, value, tries=3, shot_dir=None, same=None):
    """Find -> act -> read back -> compare, as numbers. Returns the read-back text.

    A fresh screenshot is taken each try, so a moved window or grid is found again.
    same(read_back_decimal, wanted_decimal): custom comparison (e.g. discounts,
    which Fakturama shows as negative).
    """
    same = same or (lambda got, want: got == want)
    want = to_decimal(value)
    last = None
    for attempt in range(1, tries + 1):
        shot = screen.capture(out_dir=shot_dir, name=f"grid_{header_name}_{row}_try{attempt}")
        texts = grid_texts(shot)
        try:
            point = cell_point(shot, texts, header_name, row)
        except LookupError as e:   # OCR missed a cell this time: look again on a new screenshot
            last = str(e)
            time.sleep(0.5)
            continue
        write_cell(point, value)
        time.sleep(0.3)
        last = read_cell(point)
        got = to_decimal(last)
        if got is not None and same(got, want):
            return last
    from review import ManualReview

    raise ManualReview(f"{header_name} row {row}: wanted {value}, read back {last!r} after {tries} tries")
