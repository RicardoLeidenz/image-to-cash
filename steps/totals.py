"""Read the totals block of an Order or Invoice editor and compare it with the image.

The values are grey, read-only text right of their labels, so they are read
by enlarged OCR of each label's row (form.band), never typed.
"""
import logging
from dataclasses import replace
from decimal import Decimal

from driver import form, grid, ocr_find
from review import ManualReview

log = logging.getLogger("totals")


def _shipping_label(texts):
    """'Shipping' also occurs inside "Free of shipping costs": the label is the left-most."""
    hits = ocr_find.find(texts, "Shipping")
    if not hits:
        raise ManualReview("Totals: 'Shipping' label not found")
    return min(hits, key=lambda t: t.x)


def _value_right_of(shot, texts, name, near=None, lbl=None):
    """The number on the label's row, right of it. The last one on the row wins
    (Shipping's row also holds the shipping method's text)."""
    lbl = lbl or form.label(texts, name, near=near)
    # OCR can squash a label's box ("VAT" 10 px tall, 2026-12-21): the strip
    # would cut the value in half. All totals rows share Total Net's height.
    row_h = form.label(texts, "Total Net").h
    if lbl.h < row_h:
        lbl = replace(lbl, y=lbl.cy - row_h / 2, h=row_h)
    numbers = []
    for t in form.band(shot, lbl, rows=0.4):
        value = grid.to_decimal(t.text)
        if value is not None:
            numbers.append((t.x, value))
    if not numbers:
        raise ManualReview(f"No value found right of '{name}'")
    return max(numbers)[1]


def totals_block(shot, texts):
    """Only the text of the totals block, around "Total Net", plus an enlarged
    read of it. The small grey labels can be missed by the full-page reads, and
    a grid header with the same word ("Discount", "VAT") must never stand in
    for one (2026-12-21: the only "Discount" found was the grid header)."""
    ref = form.label(texts, "Total Net")
    x0 = max(0, ref.x - 40 * ref.h)                 # "Shipping" sits far left of the others
    y0 = max(0, ref.y - 2 * ref.h)
    x1 = shot.width_px
    y1 = min(shot.height_px, ref.bottom + 20 * ref.h)   # Total is ~8 rows down; box heights vary 15-26 px
    inside = [t for t in texts if x0 <= t.cx <= x1 and y0 <= t.cy <= y1]
    enlarged = ocr_find.read_upscaled(shot.path, (x0, y0, x1 - x0, y1 - y0), 2, words=True)
    return ocr_find.dedupe(inside + enlarged)


def check(order, what):
    """Total Net, VAT, Total equal the image; Discount 0 and Shipping 0 / free (spec 4.2-4.3)."""
    shot, texts = form.snap(f"{what}_totals")
    texts = totals_block(shot, texts)
    got = {
        "Total Net": _value_right_of(shot, texts, "Total Net"),
        "VAT": _value_right_of(shot, texts, "VAT", near="Total Net"),
        # nearest to "Total Net": a docked Documents list has a "Total" column header too
        "Total": _value_right_of(shot, texts, "Total", near="Total Net"),
        "Discount": _value_right_of(shot, texts, "Discount", near="Total Net"),
        "Shipping": _value_right_of(shot, texts, "Shipping", lbl=_shipping_label(texts)),
    }
    want = {"Total Net": order.net_total, "VAT": order.vat_total, "Total": order.gross_total,
            "Discount": order.order_discount_pct, "Shipping": order.shipping}
    wrong = {k: (got[k], want[k]) for k in want if abs(got[k]) != abs(Decimal(want[k]))}
    if wrong:
        raise ManualReview(f"{what} totals differ from the image (shown, expected): {wrong}")
    shipping_row = form.band(shot, _shipping_label(texts), rows=0.4)
    if not any("free of shipping" in ocr_find.norm(t.text) for t in shipping_row):
        raise ManualReview(f"{what}: Shipping is not 'Free of shipping costs': {[t.text for t in shipping_row]}")
    log.info("%s totals match the image: %s", what, got)
    return got
