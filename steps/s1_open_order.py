"""Spec section 1.3-1.8: open a New Order and set its header fields.

1.3 Click Order in the toolbar, wait for the New Order editor.
1.4 Leave the proposed No. unchanged (it is only read and logged).
1.5 Date = extracted order date.     1.6 Cust.Ref. = external reference.
1.7 Price mode Net; VAT stays "With VAT" (checked, not changed).
1.8 The tab stays open for the rest of the run.
"""
import logging
import time

from driver import app, form, ocr_find
from review import ManualReview
from steps import context

log = logging.getLogger("s1")


# Parts of the Order editor later steps need. Fakturama does not scroll its
# editor sideways: in a narrow window the right part (the grid's Price column,
# "Create a follow-up document") is cut off and cannot be reached at all.
NEEDED = ["Price", "Create a follow-up document", "Total"]


def _missing_parts():
    shot, texts = form.snap("editor_fits")
    return [name for name in NEEDED if not ocr_find.find(texts, name)]


def ensure_editor_fits():
    """Check the whole Order editor is visible; if not, enlarge the window to
    the screen once and check again (an operator would do the same)."""
    missing = _missing_parts()
    if not missing:
        return
    log.info("Order editor cut off (%s not visible): enlarging the window", ", ".join(missing))
    log.info("Window is now %s", app.fill_screen())
    missing = _missing_parts()
    if missing:
        raise ManualReview(f"Order editor still cut off at full screen size: {missing} not visible")
    log.info("Order editor fits the window")


def run(order):
    if app.tab_titles().count("New Order") == 1:   # an untouched one is already open: use it
        tab = "New Order"
    else:
        app.toolbar("Order")
        tab = form.wait_for_tab("New Order")
        time.sleep(0.8)
    context.order_tab = form.show_tab("New Order")   # keep the tab itself, not its title
    log.info("Using tab %r", tab)
    ensure_editor_fits()

    shot, texts = form.snap("new_order")
    number = form.read_field(form.field_point(shot, form.label(texts, "No.")))
    log.info("Proposed order No. %r left unchanged", number)

    form.set_date("Date", order.order_date, what="Order date")
    form.set_text("Cust.Ref.", order.external_ref, what="Cust.Ref.")
    form.choose_popup("Date", options=["Net", "Gross", "---"], wanted="Net", what="Price mode")
    form.choose_popup("VAT", options=["With VAT", "Without VAT", "---"], wanted="With VAT", what="VAT mode",
                      near="Consultant")
    return number
