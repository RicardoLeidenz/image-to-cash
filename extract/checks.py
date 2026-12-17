"""Make sure the extracted data agrees with itself before anything is typed.

1. Two independent OCR reads (normal and 2x enlarged) must give the same data.
2. Every line net, the net total, VAT total and gross total are recomputed
   with Decimal and must equal the printed values to the cent.
3. Values the UI steps need are derived here once (product gross price).
Any disagreement raises ManualReview, before Fakturama is touched.
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from driver import ocr_find
from extract.model import Item, OrderData
from extract.parse import items_region, parse
from review import ManualReview

CENT = Decimal("0.01")
# The spec's payment-code mapping (step 2.10.4); other methods cannot be created.
PAYMENT_CODES = {
    "Bank Transfer": "Credit transfer",
    "Credit Card": "Credit card",
    "SEPA Direct Debit": "SEPA direct debit",
}


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def line_net(item: Item):
    """quantity x unit net price x (1 - discount / 100), to the cent (spec 3.16)."""
    return money(item.qty * item.unit_net * (1 - item.discount_pct / 100))


def product_gross_price(item: Item):
    """Unit net x (1 + VAT / 100), to the cent; the line discount is NOT applied (spec 3.9)."""
    return money(item.unit_net * (1 + item.vat_pct / 100))


def vat_total(items):
    """VAT per rate on the summed nets of that rate, each rounded to the cent."""
    by_rate = defaultdict(Decimal)
    for item in items:
        by_rate[item.vat_pct] += line_net(item)
    return sum((money(net * rate / 100) for rate, net in by_rate.items()), Decimal("0"))


def check_arithmetic(order: OrderData):
    problems = []
    for item in order.items:
        if line_net(item) != item.line_net:
            problems.append(f"item {item.pos} {item.sku}: printed line net {item.line_net}, computed {line_net(item)}")
    net = sum((line_net(i) for i in order.items), Decimal("0"))
    vat = vat_total(order.items)
    if net != order.net_total:
        problems.append(f"net total: printed {order.net_total}, computed {net}")
    if vat != order.vat_total:
        problems.append(f"VAT total: printed {order.vat_total}, computed {vat}")
    if net + vat != order.gross_total:
        problems.append(f"gross total: printed {order.gross_total}, computed {net + vat}")
    if problems:
        raise ManualReview("Image totals do not add up: " + "; ".join(problems))


def check_required(order: OrderData):
    problems = []
    for field in ("external_ref", "currency"):
        if not getattr(order, field):
            problems.append(field)
    d = order.debtor
    for field in ("company", "first_name", "last_name", "alias"):
        if not getattr(d, field):
            problems.append(f"debtor.{field}")
    if order.payment.is_paid and order.payment.date is None:
        problems.append("payment date (status is PAID)")
    if not order.payment.method:
        problems.append("payment method")
    for item in order.items:
        if item.qty <= 0:
            problems.append(f"item {item.pos} quantity must be positive")
        if not (0 <= item.discount_pct < 100):
            problems.append(f"item {item.pos} discount {item.discount_pct}% out of range")
        if not (0 <= item.vat_pct < 100):
            problems.append(f"item {item.pos} VAT {item.vat_pct}% out of range")
    skus = [i.sku for i in order.items]
    if len(skus) != len(set(skus)):
        problems.append(f"duplicate SKU in items {skus}")
    if problems:
        raise ManualReview("Missing or invalid values: " + ", ".join(problems))


def cross_check(first: OrderData, second: OrderData):
    """Two separate OCR reads must produce identical data."""
    a, b = first.model_dump(), second.model_dump()
    if a != b:
        diffs = _diff(a, b)
        raise ManualReview("The two OCR reads disagree: " + "; ".join(diffs[:10]))


def _diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in a.keys() | b.keys():
            out += _diff(a.get(k), b.get(k), f"{path}.{k}" if path else k)
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [f"{path}: {a!r} vs {b!r}"]


def extract(image_path) -> OrderData:
    """Image -> verified OrderData, or ManualReview explaining why not."""
    import cv2

    h, w = cv2.imread(image_path).shape[:2]
    texts = ocr_find.read(image_path)
    first = parse(texts)
    # Second, independent read: the whole page enlarged 2x, and the items table
    # cropped and enlarged on its own (small table text reads better that way).
    page2 = ocr_find.read_upscaled(image_path, (0, 0, w, h), factor=2)
    table2 = ocr_find.read_upscaled(image_path, items_region(texts, w), factor=2)
    second = parse(page2, item_texts=table2)
    cross_check(first, second)
    check_required(first)
    check_arithmetic(first)
    return first
