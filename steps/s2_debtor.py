"""Spec section 2: select the Debtor from the open Order, or create it.

2.1 Click the upper existing-contact icon beside Addresses (never the green +).
2.2 Search the Company, wait for the list.
2.3 Exact match = visible Company, First Name, Name, ZIP and City all equal the
    image (ZIP and City of the address the row's "address type" names:
    Invoice/billing or Delivery). One exact row -> select + OK. Ambiguous/conflicting -> manual review.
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


def wanted_cells(debtor, address):
    return {"Company": debtor.company, "First Name": debtor.first_name, "Name": debtor.last_name,
            "ZIP": address.zip, "City": address.city}


def row_addresses(row, debtor):
    """The image addresses a picker row may show. The row's ZIP and City are
    those of the contact's main address, whose 'address type' says which one:
    BILLING / "Invoice addr." or DELIVERY / "Delivery addr.". An unreadable
    type falls back to the billing address (Fakturama's default)."""
    kind = norm(row.cells.get("address type"))
    billing = "billing" in kind or "invoice" in kind
    delivery = "delivery" in kind
    if delivery and not billing:
        return [debtor.delivery]
    if delivery and billing:      # one address for both: it must equal both
        return [debtor.billing, debtor.delivery]
    return [debtor.billing]


def cell_matches(got, want):
    """Equal, or cut off by a narrow column ("Northstar O...") and a prefix of want."""
    if got == want:
        return True
    cut = got.rstrip(".…").strip()
    return cut != got and len(cut) >= 4 and want.startswith(cut)


def classify(rows, debtor):
    """Split dialog rows into exact matches and conflicts (same Company, other details differ)."""
    exact, conflicts = [], []
    for row in rows:
        wants = [{k: norm(v) for k, v in wanted_cells(debtor, a).items()} for a in row_addresses(row, debtor)]
        got = {k: norm(row.cells.get(k)) for k in wants[0]}
        if all(cell_matches(got[k], w[k]) for w in wants for k in w):
            exact.append(row)
        elif cell_matches(got["Company"], wants[0]["Company"]):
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


def read_address_tab(tab_text, required=True):
    """Click an address tab of the Order (found by OCR) and copy the text box under it.
    Not required and not on screen: None."""
    shot, texts = form.snap("address_tab")
    # the tab's own words: OCR can merge both tab labels into one line
    # ("Invoice addr. Delivery addr."), whose centre is on the wrong tab
    tabs = ocr_find.find(texts, tab_text) + ocr_find.find_phrase(texts, tab_text)
    if not tabs:
        # the small tab label can be missed by the full-page reads (2026-12-21):
        # read the enlarged strip right of the "Addresses" label instead
        strip = form.band(shot, form.label(texts, "Addresses"), words=True)
        tabs = ocr_find.find(strip, tab_text) + ocr_find.find_phrase(strip, tab_text)
    merged = []   # the 1x and 2x reads can return the same tab with slightly different text
    for t in tabs:
        if not any(abs(m.cx - t.cx) < m.w / 2 and abs(m.cy - t.cy) < m.h / 2 for m in merged):
            merged.append(t)
    tabs = merged
    if not tabs and not required:
        log.info("No '%s' tab on the document", tab_text)
        return None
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
    """Two different addresses: both tabs must be there and match. One address:
    the document shows a single tab, "Invoice addr." or "Delivery addr."
    depending on the address type; whichever is there must match."""
    if not debtor.same_addresses:
        check_address(read_address_tab("Invoice addr."), debtor, debtor.billing, "Invoice")
        check_address(read_address_tab("Delivery addr."), debtor, debtor.delivery, "Delivery")
        return
    found = 0
    for tab, which in (("Invoice addr.", "Invoice"), ("Delivery addr.", "Delivery")):
        text = read_address_tab(tab, required=False)
        if text is not None:
            check_address(text, debtor, debtor.billing, which)
            found += 1
    if not found:
        raise ManualReview("No 'Invoice addr.' or 'Delivery addr.' tab found on the document")


def run(order):
    debtor = order.debtor
    if not try_select(debtor):
        from steps.create_debtor import create_debtor
        create_debtor(order)
        if not try_select(debtor):
            raise ManualReview(f"New Debtor {debtor.company} was saved but cannot be selected from the Order")
    # 2.4 (verify_addresses) runs after the Order's first save: see s2b_early_save
