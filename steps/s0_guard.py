"""plan step 1 ("a retry looks before it creates"), reduced to a guard.

Open Data > Documents, search the order's Cust.Ref., and stop for manual
review if any order already carries it. A second run of the same image
therefore cannot create a duplicate order. (A full resume of a half-finished
run is listed as future work in the README.)
"""
import logging
from dataclasses import replace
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
    # tree entries carry an expand arrow, read as "›" or ">"
    in_tree = [t for t in texts if t.text.strip(" ›>»") == category and t.right < header.x]
    # a line and its own word ("› Invoices", "Invoices") are the same entry: one row
    if in_tree and all(abs(t.cy - in_tree[0].cy) < in_tree[0].h / 2 for t in in_tree):
        inp.click(*shot.to_screen(in_tree[0].cx, in_tree[0].cy))
        time.sleep(0.8)
        return True
    log.info("Documents tree lists no '%s' category", category)
    return False


def hide_documents():
    """Data > Documents opens as a panel floating over the editor. In a narrow
    window it covers the editor's fields and tabs, so it is hidden after use:
    clicking a harmless label of the editor ("Remarks") gives the editor the
    focus, and Fakturama then hides the panel. Read back: its tab is gone."""
    if "Documents" not in app.tab_titles():
        return
    shot, texts = form.snap("hide_documents")
    try:
        remarks = form.label(texts, "Remarks")
    except LookupError:
        log.info("No editor open yet; the Documents panel hides when one opens")
        return
    inp.click(*shot.to_screen(remarks.cx, remarks.cy))
    time.sleep(0.8)
    if "Documents" in app.tab_titles():
        raise ManualReview("The Documents panel stays in front of the editor")
    log.info("Documents panel hidden")


def document_rows(text):
    """Type text into the Documents search box; return (shot, rows): one OCR
    Text per listed row of the Document column."""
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
    # each number is read again from an enlarged crop of its cell: the full-page
    # read can garble it ("INV000002" read as "INY 000000")
    return shot, [replace(r, text=grid.cell_text(shot, texts, "Document", row, row_header="Document"))
                  for row, r in enumerate(listed, start=1) if r.text.strip()]


def same_number(read, number):
    """Does an OCR-read Document cell show this document number? OCR mixes up
    the letter O and the digit 0 ("P0000008"), and the row's icon in front of
    the number is sometimes read as one or two characters ("1PO000008")."""
    read, number = read.strip().upper().replace("O", "0"), number.upper().replace("O", "0")
    return read.endswith(number) and len(read) - len(number) <= 2


def search_documents(text):
    """The Document numbers listed for this search."""
    return [r.text.strip() for r in document_rows(text)[1]]


def run(order):
    has_orders = open_documents("Orders")
    if not has_orders:
        hide_documents()
        log.info("Guard passed: no orders exist yet")
        return
    found = search_documents(order.external_ref)
    hide_documents()
    if found:
        raise ManualReview(
            f"Documents already exist for Cust.Ref. {order.external_ref}: {found}. "
            "A previous run may have created them; check them before running again."
        )
    log.info("Guard passed: no order with Cust.Ref. %s", order.external_ref)
