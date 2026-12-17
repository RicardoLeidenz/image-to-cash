"""Turn OCR text of an order image into OrderData, using the printed labels.

Every value is found relative to its label ("ORDER DATE", "BILLING ADDRESS",
the "SKU" column header ...), never at a fixed pixel position. Anything that
cannot be read unambiguously raises ManualReview: nothing is guessed.
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from driver import ocr_find
from extract.model import Address, Debtor, Item, OrderData, Payment
from review import ManualReview


# ---------- small helpers -------------------------------------------------

def label(texts, name):
    hits = ocr_find.find(texts, name)
    if len(hits) != 1:
        raise ManualReview(f"Label '{name}' found {len(hits)} times on the image (expected once)")
    return hits[0]


def overlaps(a, b):
    """True if a and b share some horizontal range."""
    return a.x < b.right and b.x < a.right


def value_below(texts, name, max_gap=60):
    """The text directly below a label, sharing some of its horizontal range."""
    lbl = label(texts, name)
    below = [t for t in texts if t.y > lbl.cy and t.y - lbl.bottom < max_gap and overlaps(t, lbl) and t is not lbl]
    if not below:
        raise ManualReview(f"No value found below '{name}'")
    return min(below, key=lambda t: t.y).text.strip()


def block_below(texts, name, max_lines=8):
    """Lines stacked under a label in the same column, until a vertical gap."""
    lbl = label(texts, name)
    column = sorted(
        (t for t in texts if t.y > lbl.cy and abs(t.x - lbl.x) < 2 * lbl.h and t is not lbl),
        key=lambda t: t.y,
    )
    lines, last_bottom = [], lbl.bottom
    for t in column:
        if t.y - last_bottom > 2.5 * t.h:   # a gap: the block has ended
            break
        lines.append(t.text.strip())
        last_bottom = t.bottom
        if len(lines) == max_lines:
            break
    return lines


def to_decimal(text, field):
    cleaned = text.replace("EUR", "").replace("€", "").replace("%", "").replace(",", "").strip()
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise ManualReview(f"{field}: '{text}' is not a number")


def to_date(text, field):
    """The image states Dates: YYYY-MM-DD. Anything else is not accepted."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text.strip()):
        raise ManualReview(f"{field}: '{text}' is not a YYYY-MM-DD date")
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise ManualReview(f"{field}: '{text}' is not a valid date")


# ---------- sections ------------------------------------------------------

def parse_address(lines, which):
    """Expect exactly: name / street / ZIP City / country."""
    if len(lines) != 4:
        raise ManualReview(f"{which} address has {len(lines)} lines {lines}; expected name, street, ZIP City, country")
    name, street, zip_city, country = lines
    m = re.fullmatch(r"(\d{4,5})\s+(.+)", zip_city)
    if not m:
        raise ManualReview(f"{which} address: cannot split ZIP and city in '{zip_city}'")
    return Address(name=name, street=street, zip=m.group(1), city=m.group(2), country=country)


def split_contact(name):
    """'Marta Klein' -> ('Marta', 'Klein'). More or fewer than two words is ambiguous."""
    parts = name.split()
    if len(parts) != 2:
        raise ManualReview(f"Contact name '{name}': cannot tell first name from last name")
    return parts[0], parts[1]


def parse_debtor(texts):
    first, last = split_contact(value_below(texts, "CONTACT NAME"))
    return Debtor(
        company=value_below(texts, "COMPANY"),
        first_name=first,
        last_name=last,
        alias=value_below(texts, "CUSTOMER ALIAS"),
        email=value_below(texts, "EMAIL"),
        phone=value_below(texts, "PHONE"),
        source_customer_id=value_below(texts, "CUSTOMER ID"),
        billing=parse_address(block_below(texts, "BILLING ADDRESS"), "Billing"),
        delivery=parse_address(block_below(texts, "DELIVERY ADDRESS"), "Delivery"),
    )


def parse_payment(texts):
    status = value_below(texts, "PAID STATUS").upper()
    paid_date_text = value_below(texts, "PAYMENT DATE") if status == "PAID" else None
    return Payment(
        method=value_below(texts, "PAYMENT METHOD"),
        status=status,
        date=to_date(paid_date_text, "Payment date") if paid_date_text else None,
    )


# Column names as printed; the two two-line headers ("Unit net (EUR)",
# "Line net (EUR)") do not OCR reliably, so they are named by position:
# the column right after "Unit" and the column right after "VAT".
READABLE_HEADERS = ["#", "SKU", "Description", "Qty", "Unit", "Disc.", "VAT"]
EXPECTED_COLUMNS = ["#", "SKU", "Description", "Qty", "Unit", "unit_net", "Disc.", "VAT", "line_net"]


def item_columns(texts):
    """Return [(column name, header centre x)] for the items table, and the header."""
    sku = label(texts, "SKU")
    header_cells = sorted((t for t in texts if abs(t.cy - sku.cy) < sku.h), key=lambda t: t.x)
    names = []
    for t in header_cells:
        if t.text.strip() in READABLE_HEADERS:
            names.append(t.text.strip())
        elif names and names[-1] == "Unit":
            names.append("unit_net")
        elif names and names[-1] == "VAT":
            names.append("line_net")
        else:
            names.append(f"?{t.text}")
    if names != EXPECTED_COLUMNS:
        raise ManualReview(f"Items table columns not recognised: {names}")
    return [(n, t.cx) for n, t in zip(names, header_cells)], sku


def parse_items(texts):
    columns, header = item_columns(texts)
    # The table ends above the totals labels (they are not exactly level, so take the highest)
    end_y = min(label(texts, n).y for n in ("NET TOTAL", "VAT TOTAL", "GROSS TOTAL")) - 5
    body = sorted((t for t in texts if header.bottom + 5 < t.y < end_y), key=lambda t: t.cy)

    rows = []  # group texts into rows by vertical position
    for t in body:
        if rows and abs(t.cy - rows[-1][-1].cy) < t.h:
            rows[-1].append(t)
        else:
            rows.append([t])

    items = []
    for row in rows:
        cells = {}
        for t in row:  # each text goes to the column whose header centre is nearest
            name = min(columns, key=lambda c: abs(c[1] - t.cx))[0]
            if name in cells:
                raise ManualReview(f"Item row has two values in column {name}: {cells[name]!r}, {t.text!r}")
            cells[name] = t.text.strip()
        missing = [n for n in EXPECTED_COLUMNS if n not in cells]
        if missing:
            raise ManualReview(f"Item row {cells} is missing {missing}")
        pos = cells["#"]
        items.append(Item(
            pos=int(pos) if pos.isdigit() else 0,
            sku=cells["SKU"],
            description=cells["Description"],
            qty=to_decimal(cells["Qty"], f"Item {pos} qty"),
            unit=cells["Unit"],
            unit_net=to_decimal(cells["unit_net"], f"Item {pos} unit net"),
            discount_pct=to_decimal(cells["Disc."], f"Item {pos} discount"),
            vat_pct=to_decimal(cells["VAT"], f"Item {pos} VAT"),
            line_net=to_decimal(cells["line_net"], f"Item {pos} line net"),
        ))
    if not items:
        raise ManualReview("No item rows found")
    if [i.pos for i in items] != list(range(1, len(items) + 1)):
        raise ManualReview(f"Item numbers are not 1..n in order: {[i.pos for i in items]}")
    return items


def items_region(texts, image_width):
    """(x, y, w, h) of the items table: from the ITEMS label down to the totals labels."""
    top = label(texts, "ITEMS")
    bottom = max(label(texts, n).bottom for n in ("NET TOTAL", "VAT TOTAL", "GROSS TOTAL"))
    return 0, top.y - 5, image_width, bottom - top.y + 15


def parse(texts, item_texts=None):
    """OCR texts of the whole image -> OrderData.

    item_texts: optional separate OCR of the items region (see items_region).
    """
    return OrderData(
        external_ref=value_below(texts, "EXTERNAL REFERENCE"),
        order_date=to_date(value_below(texts, "ORDER DATE"), "Order date"),
        currency=value_below(texts, "CURRENCY"),
        debtor=parse_debtor(texts),
        payment=parse_payment(texts),
        items=parse_items(item_texts or texts),
        net_total=to_decimal(value_below(texts, "NET TOTAL"), "Net total"),
        vat_total=to_decimal(value_below(texts, "VAT TOTAL"), "VAT total"),
        gross_total=to_decimal(value_below(texts, "GROSS TOTAL"), "Gross total"),
    )
