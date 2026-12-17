"""Spec section 2: select the Debtor from the open Order, or create it.

2.1 Click the upper existing-contact icon beside Addresses (never the green +).
2.2 Search the Company, wait for the list.
2.3 Exact match = visible Company, First Name, Name, ZIP and City all equal the
    image. One exact row -> select + OK. Ambiguous/conflicting -> manual review.
    None -> Cancel and create (create branch: create_debtor, block 6).
2.4 Confirm the Order's Invoice address and Delivery address match the image.
"""
import logging
import time

from driver import clipboard, form, icon_find, input as inp, ocr_find, table
from review import ManualReview

log = logging.getLogger("s2")
COLUMNS = ["No.", "First Name", "Name", "Company", "ZIP", "City", "address type"]   # "address type" bounds City


def norm(text):
    return " ".join((text or "").split()).casefold()


def wanted_cells(debtor):
    return {"Company": debtor.company, "First Name": debtor.first_name, "Name": debtor.last_name,
            "ZIP": debtor.billing.zip, "City": debtor.billing.city}


def cell_matches(got, want):
    """Equal, or cut off by a narrow column ("Northstar O...") and a prefix of want."""
    if got == want:
        return True
    cut = got.rstrip(".…").strip()
    return cut != got and len(cut) >= 4 and want.startswith(cut)


def classify(rows, debtor):
    """Split dialog rows into exact matches and conflicts (same Company, other details differ)."""
    want = {k: norm(v) for k, v in wanted_cells(debtor).items()}
    exact, conflicts = [], []
    for row in rows:
        got = {k: norm(row.cells.get(k)) for k in want}
        if all(cell_matches(got[k], want[k]) for k in want):
            exact.append(row)
        elif cell_matches(got["Company"], want["Company"]):
            conflicts.append(row)
    return exact, conflicts


def open_address_picker():
    shot, texts = form.snap("order_addresses")
    point, score = icon_find.find_near(shot, form.label(texts, "Addresses"), "select_contact")
    log.info("Existing-contact icon found beside Addresses (match %.2f)", score)
    inp.click(*point)
    return table.dialog("Select the address")


def try_select(debtor):
    """Return True if exactly one matching Debtor was selected, False if none exists."""
    win = open_address_picker()
    table.search(win, debtor.company)
    rows = table.read_rows(win, "Company", "No.", COLUMNS)
    log.info("Address search '%s': %d row(s) %s", debtor.company, len(rows), [r.cells for r in rows])
    exact, conflicts = classify(rows, debtor)
    if len(exact) > 1:
        table.cancel(win)
        raise ManualReview(f"{len(exact)} Debtors match {debtor.company} exactly: ambiguous")
    if conflicts:
        table.cancel(win)
        raise ManualReview(f"Debtor '{debtor.company}' exists with different details: {[r.cells for r in conflicts]}")
    if not exact:
        table.cancel(win)
        log.info("No exact Debtor for %s: creation branch", debtor.company)
        return False
    table.choose(win, exact[0])
    log.info("Selected Debtor %s", exact[0].cells)
    return True


def read_address_tab(tab_text):
    """Click an address tab of the Order (found by OCR) and copy the text box under it."""
    shot, texts = form.snap("address_tab")
    # the tab's own words: OCR can merge both tab labels into one line
    # ("Invoice addr. Delivery addr."), whose centre is on the wrong tab
    tabs = ocr_find.find(texts, tab_text) + ocr_find.find_phrase(texts, tab_text)
    merged = []   # the 1x and 2x reads can return the same tab with slightly different text
    for t in tabs:
        if not any(abs(m.cx - t.cx) < m.w / 2 and abs(m.cy - t.cy) < m.h / 2 for m in merged):
            merged.append(t)
    tabs = merged
    if len(tabs) != 1:
        raise ManualReview(f"Order address tab '{tab_text}' found {len(tabs)} times")
    tab = tabs[0]
    inp.click(*shot.to_screen(tab.cx, tab.cy))
    time.sleep(1.0)
    text = form.read_field(shot.to_screen(tab.cx, tab.bottom + 1.5 * tab.h))
    if text is None:
        raise ManualReview(f"The {tab_text} box on the document is empty or could not be copied")
    return text


def check_address(text, debtor, address, which):
    """Every part of the expected address must appear in the Order's address text."""
    flat = norm(text.replace("\r", "\n"))
    # Fakturama writes the company and contact as the first lines of BOTH
    # addresses; the delivery site name ("additional name") is stored on the
    # Debtor but not printed in the Order's box, so it is only warned about.
    parts = [debtor.company, f"{debtor.first_name} {debtor.last_name}",
             address.street, address.zip, address.city]
    if which != "Invoice" and norm(address.name) not in flat:
        log.warning("%s address on the document does not show the site name %r (Fakturama format)",
                    which, address.name)
    missing = [p for p in parts if p and norm(p) not in flat]
    if missing:
        raise ManualReview(f"{which} address on the document is missing {missing}: {text!r}")
    log.info("%s address on the document matches: %r", which, text)


def verify_addresses(debtor):
    check_address(read_address_tab("Invoice addr."), debtor, debtor.billing, "Invoice")
    if not debtor.same_addresses:
        check_address(read_address_tab("Delivery addr."), debtor, debtor.delivery, "Delivery")


def run(order):
    debtor = order.debtor
    if not try_select(debtor):
        from steps.create_debtor import create_debtor
        create_debtor(order)
        if not try_select(debtor):
            raise ManualReview(f"New Debtor {debtor.company} was saved but cannot be selected from the Order")
    # 2.4 (verify_addresses) runs after the Order's first save: see s2b_early_save
