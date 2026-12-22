"""Spec section 4: complete and save the Order, prove it, open the follow-up Invoice.

4.1 Addresses and lines were already verified in steps 2 and 3.
4.2-4.3 Discount 0%, Shipping free / 0.00, Total Net, VAT, Total = the image.
4.4 Save (the second save: see s2b_early_save).
4.5 Data > Documents: exactly one Order row for the Cust.Ref., with this
    Order's number. Then the Order tab is closed and reopened from that row:
    the reopened Order's totals and lines decide (plan: "the reopened
    record decides").
4.6-4.7 Invoice from the "Create a follow-up document" area (never the toolbar
    Invoice button), wait for the New Invoice editor.
"""
import logging
import time

from driver import app, form, grid, input as inp, screen
from review import ManualReview
from steps import context, s0_guard, totals
from steps.save import save

log = logging.getLogger("s4")


def reopen_from_documents(cust_ref, number, category):
    """Close the document's tab, find its single row in Data > Documents, double-click it.
    Returns the reopened tab."""
    form.close_tab(number)
    s0_guard.open_documents(category)
    shot, rows = s0_guard.document_rows(cust_ref)
    listed = [r.text.strip() for r in rows]
    if len(rows) != 1 or not s0_guard.same_number(listed[0], number):
        raise ManualReview(f"Documents > {category} for {cust_ref}: expected only {number}, found {listed}")
    log.info("Documents > %s lists exactly %s for Cust.Ref. %s", category, number, cust_ref)
    inp.double_click(*shot.to_screen(rows[0].cx, rows[0].cy))
    title = form.wait_for_tab(number)
    time.sleep(1.0)
    s0_guard.restore_documents()     # the reopened editor gets its full size
    log.info("reopened %r", title)
    return form.show_tab(number)


def check_lines(order, what):
    shot = screen.capture(name=f"{what}_lines")
    texts = grid.grid_texts(shot)
    count = grid.line_count(texts)
    if count != len(order.items):
        raise ManualReview(f"{what} has {count} lines, the image has {len(order.items)}")
    for row, item in enumerate(order.items, start=1):
        price = grid.to_decimal(grid.cell_text(shot, texts, "Price", row, shape=grid.MONEY))
        if price != item.line_net:
            raise ManualReview(f"{what} line {row} Price is {price}, the image says {item.line_net}")
    log.info("%s has %d lines with the image's line prices", what, count)


def open_follow_up_invoice():
    shot, texts = form.snap("follow_up")
    # "~": substring, OCR misreads the end ("Create a follow-uo document", 2026-12-21)
    label = form.label(texts, "Invoice", near="~Create a follow")
    inp.click(*shot.to_screen(label.cx, label.cy - 1.5 * label.h))   # the icon above its caption
    title = form.wait_for_tab("New Invoice", timeout=10)
    time.sleep(1.0)
    context.invoice_tab = form.show_tab(title)   # keep the tab itself, not its title
    log.info("follow-up Invoice opened: %r", title)


def run(order):
    totals.check(order, "Order")
    number = save(context.order_tab)
    context.order_number = number
    context.order_tab = reopen_from_documents(order.external_ref, number, "Orders")
    totals.check(order, "Reopened Order")
    check_lines(order, "Reopened Order")
    open_follow_up_invoice()
