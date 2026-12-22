"""Step 5 of the spec: the follow-up Invoice, made paid.

5.1 Invoice No. and dates are left as Fakturama proposes; Cust.Ref., Order
    Date, VAT mode, lines and totals copied from the Order are confirmed.
5.2 Payment method chosen from the pop-up (stop if it is not offered).
5.3 "paid" ticked; payment date and value set from the image.
5.4 Saved, then the addresses checked (after the save, like the Order: see
    s2b_early_save for the Fakturama save bug this avoids).
5.5 Data > Documents: the Invoice is listed once; the Order is still listed.
5.6 The Invoice is reopened and its payment fields read back.
5.7 Stop: no Delivery, Correction or Dunning is created.
"""
import logging
import re
import time

from driver import form, input as inp, ocr_find, screen
from driver.grid import to_decimal
from review import ManualReview
from steps import context, s0_guard, s2_debtor, s4_save_order, totals
from steps.save import save

log = logging.getLogger("invoice")

# An open macOS menu marks its current entry with a check, which OCR reads as "v", "V" or "✓"
CHECK = re.compile(r"^[vV✓✔]\s+")


# ---- 5.1 fields copied from the Order -------------------------------------

def check_copied_fields(order):
    shot, texts = form.snap("invoice_header")
    number = form.read_field(form.field_point(shot, form.label(texts, "No.")))
    log.info("Proposed Invoice No. %r left unchanged", number)

    cust_ref = form.read_field(form.field_point(shot, form.label(texts, "Cust.Ref.")))
    if cust_ref != order.external_ref:
        raise ManualReview(f"Invoice Cust.Ref. is {cust_ref!r}, the image says {order.external_ref!r}")

    order_date = form.parse_fakturama_date(form.read_field(form.field_point(shot, form.label(texts, "Order Date"))))
    if order_date != order.order_date:
        raise ManualReview(f"Invoice Order Date is {order_date}, the image says {order.order_date}")

    vat_row = form.band(shot, form.label(texts, "VAT", near="Order Date"))
    if not any(t.text.strip() == "With VAT" for t in vat_row):
        raise ManualReview(f"Invoice VAT mode is not 'With VAT': {[t.text for t in vat_row]}")

    s4_save_order.check_lines(order, "Invoice")
    totals.check(order, "Invoice")
    log.info("Invoice copied Cust.Ref., Order Date, VAT mode, lines and totals correctly")


# ---- 5.2 payment method ----------------------------------------------------

def _open_payment_menu():
    """Click the payment pop-up (the first text right of "paid") and OCR the open menu."""
    shot, texts, paid = form.snap_label("payment", "paid")
    right = sorted((t for t in form.band(shot, paid) if t.x > paid.right), key=lambda t: t.x)
    if not right:
        raise ManualReview("Payment pop-up not found right of 'paid'")
    popup = right[0]
    inp.click(*shot.to_screen(popup.cx, popup.cy))
    time.sleep(0.8)
    shot2 = screen.capture(name="payment_menu")
    h = paid.h
    return ocr_find.read_upscaled(shot2.path, (paid.x, popup.y - 10 * h, popup.right - paid.x + 15 * h, 20 * h), 2)


def _checked(entries):
    return [CHECK.sub("", t.text).strip() for t in entries if CHECK.match(t.text)]


def set_payment_method(method):
    """Choose the method; read back = reopening the menu shows the check on it alone."""
    for attempt in range(1, form.TRIES + 1):
        entries = _open_payment_menu()
        if _checked(entries) == [method]:
            inp.key("escape")
            log.info("Payment method = %r (checked in the open menu)", method)
            return
        hits = [t for t in entries if CHECK.sub("", t.text).strip() == method]
        if len(hits) != 1:
            inp.key("escape")
            raise ManualReview(f"Payment method {method!r} is not offered once on the Invoice: "
                               f"{[t.text for t in entries]}")
        shot = screen.capture(name="payment_menu_pick")
        inp.click(*shot.to_screen(hits[0].cx, hits[0].cy))
        time.sleep(0.5)
        log.info("Payment method: chose %r (was %r), verifying", method, _checked(entries))
    raise ManualReview(f"Payment method {method!r} could not be selected")


# ---- 5.3 paid, date, value ---------------------------------------------------

def _paid_fields_shown():
    """Ticked "paid" swaps "Due Days / Pay Until" for "at <date> / Value"."""
    shot, texts, paid = form.snap_label("paid", "paid")
    row = [t.text.strip() for t in form.band(shot, paid, words=True)]   # words: "Value $678.30" is split
    return shot, paid, "Value" in row and "Due Days" not in row


def tick_paid():
    shot, paid, shown = _paid_fields_shown()
    if not shown:
        inp.click(*shot.to_screen(paid.x - 0.65 * paid.h, paid.cy))   # the box just left of its label
        time.sleep(0.8)
        shot, paid, shown = _paid_fields_shown()
    if not shown:
        raise ManualReview("'paid' could not be ticked (no payment date / Value fields)")
    log.info("paid ticked (payment date and Value fields shown)")


def set_payment(order):
    p = order.payment
    if not p.is_paid:
        raise ManualReview(f"Payment status is {p.status!r}; only PAID is handled")
    set_payment_method(p.method)
    tick_paid()
    form.set_date("at", p.date, what="Payment date", row_of="paid")
    form.set_text("Value", f"{order.gross_total:.2f}", what="Paid value", row_of="paid",
                  same=lambda got, _: to_decimal(got) == order.gross_total)


# ---- 5.6 read the payment back ---------------------------------------------

def verify_payment(order, what):
    p = order.payment
    shot, paid, shown = _paid_fields_shown()
    if not shown:
        raise ManualReview(f"{what}: 'paid' is not ticked")
    entries = _open_payment_menu()
    inp.key("escape")
    if _checked(entries) != [p.method]:
        raise ManualReview(f"{what}: payment method is {_checked(entries)}, expected {p.method!r}")
    shot, texts, at = form.snap_label("payment_readback", "at", row_of="paid")
    paid_on = form.parse_fakturama_date(form.read_field(form.field_point(shot, at)))
    value_label = form.label_in_row(shot, texts, "Value", "paid")
    value = to_decimal(form.read_field(form.field_point(shot, value_label)))
    if paid_on != p.date or value != order.gross_total:
        raise ManualReview(f"{what}: paid on {paid_on} value {value}, expected {p.date} / {order.gross_total}")
    log.info("%s is paid: %s on %s, value %.2f", what, p.method, paid_on, value)


def run(order):
    form.show_tab(context.invoice_tab)
    check_copied_fields(order)
    set_payment(order)
    number = save(context.invoice_tab)
    s2_debtor.verify_addresses(order.debtor)

    context.invoice_tab = s4_save_order.reopen_from_documents(order.external_ref, number, "Invoices")
    s0_guard.open_documents("Orders")
    shot, rows = s0_guard.document_rows(order.external_ref)
    if len(rows) != 1 or not s0_guard.same_number(rows[0].text, context.order_number):
        raise ManualReview(f"Documents > Orders no longer lists only {context.order_number}: {[r.text for r in rows]}")
    log.info("Documents > Orders still lists %s", context.order_number)
    s0_guard.hide_documents()

    # by number: moving the Documents panel can replace the tab's AX element
    context.invoice_tab = form.show_tab(number)
    totals.check(order, "Reopened Invoice")
    verify_payment(order, "Reopened Invoice")
    log.info("Stopping here (5.7): no Delivery, Invoice Correction or Dunning is created")
