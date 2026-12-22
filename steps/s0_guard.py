"""plan step 1 ("a retry looks before it creates"), reduced to a guard.

Open Data > Documents, search the order's Cust.Ref., and stop for manual
review if any order already carries it. A second run of the same image
therefore cannot create a duplicate order. (A full resume of a half-finished
run is listed as future work in the README.)
"""
import logging
from dataclasses import replace
import time

from driver import app, form, grid, input as inp, ocr_find
from review import ManualReview
from steps import data_list

log = logging.getLogger("s0")


# True while the Documents panel is maximized by toggle_documents_size().
_maximized = False


def toggle_documents_size():
    """Double-click the Documents tab: Fakturama (Eclipse) maximizes the panel,
    or restores it if it is maximized. What a person does with a cramped list."""
    global _maximized
    tab = form.find_tab("Documents")
    x, y, w, h = app.frame(tab)
    inp.double_click(x + w / 2, y + h / 2)
    time.sleep(1.2)
    _maximized = not _maximized
    log.info("Documents panel %s", "maximized" if _maximized else "restored")


# The Data panels that share a stack with Documents; every other tab is an editor.
PANELS = {"Documents", "Creditors", "Debtors", "Products", "VATs", "Shippings", "terms of payment"}


def restore_documents():
    """Undo toggle_documents_size(), so the editors get their full size back.

    Restoring leaves the Documents panel docked under the editor, where its
    column headers ("Cust.Ref.", "Total") repeat the editor's labels. So the
    editor area is then maximized again (double-click the editor tab in front),
    the layout a fresh workspace starts with. Read back: Documents is gone."""
    if not _maximized:
        return
    toggle_documents_size()
    if "Documents" not in app.tab_titles():
        return
    editors = [t for t in app.find(role="AXRadioButton") if app.ax_name(t) not in PANELS]
    front = [t for t in editors if app.ax_get(t, "AXValue") == 1]
    if len(front) != 1:
        raise ManualReview(f"Cannot tell which editor is in front: {[app.ax_name(t) for t in front]}")
    x, y, w, h = app.frame(front[0])
    inp.double_click(x + w / 2, y + h / 2)
    time.sleep(1.2)
    if "Documents" in app.tab_titles():
        raise ManualReview("The Documents panel stays docked under the editor")
    log.info("editor %r maximized again, Documents panel tucked away", app.ax_name(front[0]))


def _header(shot, texts):
    """The list's "Document" column header, or None. The small grey header can
    be missed by the full-page reads (2026-12-21), so the top half of the
    screen is read again, enlarged, before giving up. Its texts are added to
    `texts` so the tree entries found later share the same reads."""
    try:
        return form.label(texts, "Document")
    except LookupError:
        pass
    extra = ocr_find.read_upscaled(shot.path, (0, 0, shot.width_px, shot.height_px // 2), 2, words=True)
    texts[:] = ocr_find.dedupe(texts + extra)
    try:
        return form.label(texts, "Document")
    except LookupError:
        return None


def open_documents(category="Orders"):
    """Open Data > Documents; select a category in its tree if it is listed.

    The panel is always maximized first. Eclipse opens it in whatever shape it
    likes: a narrow column where headers and numbers are cut off ("Docu...",
    "PO00..."), or an overlay along the bottom that hides as soon as the focus
    moves (2026-12-21: it vanished while the search text was read back).
    Maximized, it is one stable, full-size layout. Callers restore it with
    restore_documents() / hide_documents().
    """
    app.menu("Data", "Documents")
    time.sleep(1.0)
    if not _maximized:
        toggle_documents_size()
    shot, texts = form.snap("documents")
    header = _header(shot, texts)
    if header is None:
        raise ManualReview("Documents list: 'Document' header not readable with the panel maximized")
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
    restore_documents()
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
        # After a maximize and restore the panel is docked below the editor
        # instead of floating over it: fine, as long as the editor is whole.
        from steps.s1_open_order import NEEDED
        _, texts = form.snap("documents_docked")
        missing = [name for name in NEEDED if not ocr_find.find(texts, name)]
        if missing:
            raise ManualReview(f"The Documents panel stays in front of the editor ({missing} not visible)")
        log.info("Documents panel docked below the editor; editor fully visible")
        return
    log.info("Documents panel hidden")


def document_rows(text):
    """Type text into the Documents search box; return (shot, rows): one OCR
    Text per listed row of the Document column."""
    # the full-page reads miss "Search:" once the field holds text: data_list's strip read finds it
    shot, texts = form.snap("documents_list")
    header = _header(shot, texts)
    if header is None:
        raise ManualReview("Documents list: 'Document' header not readable before the search")
    _, point = data_list.search_point(shot, header)
    data_list.type_search(point, text, "Documents")
    time.sleep(1.0)
    shot, texts = form.snap("documents_search")
    if _header(shot, texts) is None:      # also adds the enlarged top-half read to texts
        raise ManualReview("Documents list: 'Document' header not readable after the search")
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
    return shot, [replace(r, text=grid.cell_text(shot, texts, "Document", row, row_header="Document", shape=DOC_NUMBER))
                  for row, r in enumerate(listed, start=1) if r.text.strip()]


# PO000006, INV000001: letters then digits (OCR may read O as 0, and the row's
# icon as one or two leading characters)
DOC_NUMBER = r"[^A-Za-z]{0,2}[A-Za-z]{0,2}[A-Za-z][A-Za-z0][0-9Oo]{4,}"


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
