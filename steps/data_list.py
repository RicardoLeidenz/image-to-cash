"""The small list panels under Data (terms of payment, VATs): open, filter,
read rows, press the green "+".

Their text is small and cut off ("Bank Tran..."), and the full-page OCR
misses parts of them, so they are read in enlarged strips anchored on the
list's first column header, "Standard".
"""
import logging
import time

from driver import app, clipboard, form, icon_find, input as inp, ocr_find
from review import ManualReview

log = logging.getLogger("data_list")


def open_list(menu_item):
    """Data > menu_item; returns (shot, texts, header). The header is the
    list's "Standard" column title: the "Standard" that has "Name" on its
    row (an open editor can show a "Standard" label too)."""
    app.menu("Data", menu_item)
    form.wait_for_tab(menu_item)
    time.sleep(0.8)
    shot, texts = form.snap(menu_item.replace(" ", "_"))
    names = ocr_find.find(texts, "Name")
    headers = [t for t in ocr_find.find(texts, "Standard")
               if any(abs(n.cy - t.cy) < t.h / 2 and n.x > t.x for n in names)]
    headers = ocr_find.dedupe(headers)
    if len(headers) != 1:
        raise ManualReview(f"{menu_item}: expected one list header row, found {len(headers)}")
    return shot, texts, headers[0]


def search_point(shot, header):
    """The list's "Search:" label and a point inside its field. Found by 2x
    OCR of the strip above the header: the full-page read misses the label
    once the field holds text."""
    # the strip ends at the header's top edge, so the Search line is never cut in half
    strip = ocr_find.read_upscaled(shot.path, (header.x, header.y - 5 * header.h,
                                               shot.width_px - header.x, 5 * header.h), 2, words=True)
    hits = sorted(ocr_find.find(strip, "Search:"), key=lambda t: t.w)   # line or word; narrowest box
    if not hits:
        raise ManualReview("Data list: Search field not found")
    label = hits[0]
    return label, shot.to_screen(label.right + 3 * label.h, label.cy)


def type_search(point, text, what):
    """Type `text` into the Search field at point ("" clears it) and read it back."""
    for attempt in range(1, 4):
        inp.click(*point)
        if text:
            clipboard.paste_replace(text)
        else:
            inp.key("a", cmd=True)
            inp.key("delete")
        inp.key("return")
        time.sleep(0.8)
        inp.click(*point)
        got = clipboard.copy_selection()
        if (got or "") == text:
            log.info("%s filtered by %r", what, text)
            return
        log.warning("%s filter: wanted %r, read back %r (try %d)", what, text, got, attempt)
    raise ManualReview(f"{what}: could not set the search filter to {text!r}")


def set_filter(menu_item, text):
    """Type `text` into the list's Search field ("" clears it) and read it back."""
    shot, texts, header = open_list(menu_item)
    label, point = search_point(shot, header)
    type_search(point, text, menu_item)
    shot, texts = form.snap(f"{menu_item.replace(' ', '_')}_filtered")
    return shot, texts, header


def rows(shot, header, texts):
    """The list's rows as lists of Text (left to right), read at 3x below the header.

    Only rows with text in the Name column count. The strip runs to the right
    edge of the screen, and in a wide window it also catches Fakturama's
    right-hand toolbar (2026-12-21: its "%" VATs icon was counted as a
    payment-method row in an empty list). Every real row has a name.
    """
    found = ocr_find.read_upscaled(shot.path, (header.x, header.bottom, shot.width_px - header.x,
                                               20 * header.h), 3)
    out = []
    for t in sorted(found, key=lambda t: t.cy):
        if out and abs(t.cy - out[-1][0].cy) < header.h * 0.6:
            out[-1].append(t)
        else:
            out.append([t])
    name_x = column_x(shot, texts, header, "Name")
    desc_x = column_x(shot, texts, header, "Description")
    named = [r for r in out if any(name_x - 10 <= t.x < desc_x - 10 for t in r)]
    if len(named) != len(out):
        log.info("ignored %d line(s) with nothing in the Name column: %s",
                 len(out) - len(named), [[t.text for t in r] for r in out if r not in named])
    return [sorted(r, key=lambda t: t.x) for r in named]


def press_add(shot, header):
    """Click the green "+" above-right of the Search label (not in the AX tree).
    One retry on a fresh screenshot: once the match was 0.73 for no visible reason."""
    for attempt in (1, 2):
        label, _ = search_point(shot, header)
        try:
            point, score = icon_find.find_near(shot, label, "list_add", above=5, below=0, left=0, right=6)
            break
        except ManualReview:
            if attempt == 2:
                raise
            log.warning("list add button not matched, retrying on a fresh screenshot")
            inp.move(*shot.to_screen(header.x, header.y + 10 * header.h))   # mouse away from the buttons
            time.sleep(0.5)
            shot, _ = form.snap("list_add_retry")
    log.info("list add button found beside Search: at %s (match %.2f)", (int(label.x), int(label.y)), score)
    inp.click(*point)


def column_x(shot, texts, header, name):
    """Left edge of the column titled `name` on the list's header row.
    Only text right of the "Standard" header counts: an editor open on the
    left can have a "Name" label at the same height. The small grey headers
    can be garbled by the full-page reads ("mescriotion", 2026-12-21), so the
    header row is then read again from an enlarged strip."""
    def on_row(pool):
        return ocr_find.dedupe([t for t in ocr_find.find(pool, name)
                                if abs(t.cy - header.cy) < header.h / 2 and t.x > header.x])

    hits = on_row(texts)
    if len(hits) != 1:
        strip = form.band(shot, header, rows=0.5, x_from=header.x, words=True)
        hits = on_row(strip)
    if len(hits) != 1:
        raise ManualReview(f"Data list: column {name!r} found {len(hits)} times on the header row")
    return hits[0].x
