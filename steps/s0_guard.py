"""plan step 1 ("a retry looks before it creates"), reduced to a guard.

Open Data > Documents, search the order's Cust.Ref., and stop for manual
review if any order already carries it. A second run of the same image
therefore cannot create a duplicate order. (A full resume of a half-finished
run is listed as future work in the README.)
"""
import logging
import time

from driver import app, form, grid, input as inp
from review import ManualReview

log = logging.getLogger("s0")


def open_documents(category="Orders"):
    """Open Data > Documents; select a category in its tree if it is listed."""
    app.menu("Data", "Documents")
    time.sleep(1.0)
    shot, texts = form.snap("documents")
    header = form.label(texts, "Document")
    in_tree = [t for t in texts if t.text.strip() == category and t.right < header.x]
    if len(in_tree) == 1:
        inp.click(*shot.to_screen(in_tree[0].cx, in_tree[0].cy))
        time.sleep(0.8)
        return True
    log.info("Documents tree lists no '%s' category", category)
    return False


def search_documents(text):
    """Type text into the Documents search box; return the Document numbers listed."""
    form.set_text("Search:", text, what="Documents search")
    time.sleep(1.0)
    shot, texts = form.snap("documents_search")
    rows, (_, _, header) = grid.column_cells(texts, "Document")
    # the Documents panel floats over the editor: text further down (e.g. the
    # Order's "Total Gross") is not a row. Rows follow the header without a gap.
    listed, last = [], header
    for r in rows:
        if r.cy - last.cy > 2.5 * header.h:
            break
        listed.append(r)
        last = r
    return [r.text.strip() for r in listed if r.text.strip()]


def run(order):
    has_orders = open_documents("Orders")
    if not has_orders:
        log.info("Guard passed: no orders exist yet")
        return
    found = search_documents(order.external_ref)
    if found:
        raise ManualReview(
            f"Documents already exist for Cust.Ref. {order.external_ref}: {found}. "
            "A previous run may have created them; check them before running again."
        )
    log.info("Guard passed: no order with Cust.Ref. %s", order.external_ref)
