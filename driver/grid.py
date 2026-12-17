"""Edit and read cells in Fakturama's item grid (an Eclipse NatTable).

The grid is invisible to accessibility, so it is found with OCR:
  1. find the column header by its text ("Qty.", "U.Price", ...)
  2. the column spans from that header to the next header on the same row
     (numbers are right-aligned, so a value does not sit under its header)
  3. rows are the OCR lines inside that span, below the header, top to bottom
A double-click opens the cell editor; the clipboard reads the value back.
Positions come from the screenshot just taken and are used once.
"""
import time
from decimal import Decimal, InvalidOperation

from driver import clipboard, input as inp, ocr_find, screen


def grid_texts(shot):
    """OCR a screenshot for grid work: high contrast (selected rows stay readable)
    and word-level boxes (merged neighbouring cells are split again)."""
    return ocr_find.read(shot.path, contrast=True, words=True)


def column_span(texts, header_name):
    """(left, right, header) in pixels for the named column.

    The column runs from its header to the next header text on the same row.
    """
    header = ocr_find.find_one(texts, header_name)
    same_row = [t for t in texts if abs(t.cy - header.cy) < header.h / 2 and t.x > header.right]
    right = min((t.x for t in same_row), default=header.right + 4 * header.w)
    return header.x, right, header


def column_cells(texts, header_name):
    """One OCR text per visible row in the column, top to bottom (row 1 first).

    Only texts that fit inside the column count, so a line that Vision merged
    across two columns is ignored (its single words are used instead).
    """
    left, right, header = column_span(texts, header_name)
    pad = header.h / 2
    inside = sorted(
        (t for t in texts if t.y > header.bottom and t.x >= left - pad and t.right <= right + pad),
        key=lambda t: t.y,
    )
    rows = []
    for t in inside:  # a line and its own words sit on the same row: keep one
        if not rows or abs(t.cy - rows[-1].cy) > t.h / 2:
            rows.append(t)
    return rows, (left, right, header)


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


def to_decimal(text):
    """'$1,234.50' / '-10.00 %' / '3.00' -> Decimal. None if it is not a number."""
    if text is None:
        return None
    cleaned = text.replace("$", "").replace("€", "").replace("%", "").replace(",", "").replace("EUR", "").strip()
    try:
        return Decimal(cleaned)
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


def set_and_verify(header_name, row, value, tries=3, shot_dir=None):
    """Find -> act -> read back -> compare, as numbers. Returns the read-back text.

    A fresh screenshot is taken each try, so a moved window or grid is found again.
    """
    want = to_decimal(value)
    last = None
    for attempt in range(1, tries + 1):
        shot = screen.capture(out_dir=shot_dir, name=f"grid_{header_name}_{row}_try{attempt}")
        texts = grid_texts(shot)
        point = cell_point(shot, texts, header_name, row)
        write_cell(point, value)
        time.sleep(0.3)
        last = read_cell(point)
        if to_decimal(last) == want:
            return last
    raise RuntimeError(f"{header_name} row {row}: wanted {value}, read back {last!r} after {tries} tries")
