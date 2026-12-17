"""Golden test: the supplied order image must extract to exactly these values.

The image is not in the repo (shared material stays outside it). Point
ORDER_IMAGE at it, or keep it at ../reference/SALES ORDER INPUT.png.
"""
import os
from datetime import date
from decimal import Decimal

import pytest

from extract.checks import extract, product_gross_price

IMAGE = os.environ.get(
    "ORDER_IMAGE",
    os.path.join(os.path.dirname(__file__), "..", "..", "reference", "SALES ORDER INPUT.png"),
)

pytestmark = pytest.mark.skipif(not os.path.exists(IMAGE), reason=f"order image not found at {IMAGE}; set ORDER_IMAGE")


@pytest.fixture(scope="module")
def order():
    return extract(IMAGE)


def test_header(order):
    assert order.external_ref == "WEB-2026-0714-A17"
    assert order.order_date == date(2026, 7, 14)
    assert order.currency == "EUR"


def test_debtor(order):
    d = order.debtor
    assert (d.company, d.first_name, d.last_name, d.alias) == ("Northstar Office GmbH", "Marta", "Klein", "NORTHSTAR-BERLIN")
    assert (d.email, d.phone) == ("marta.klein@example.test", "+49 30 5550 1420")
    assert (d.billing.street, d.billing.zip, d.billing.city, d.billing.country) == ("Friedrichstrasse 88", "10117", "Berlin", "Germany")
    assert (d.delivery.name, d.delivery.street, d.delivery.zip) == ("Northstar Office Warehouse", "Beusselstrasse 44", "10553")
    assert not d.same_addresses


def test_payment(order):
    assert order.payment.method == "Bank Transfer"
    assert order.payment.is_paid
    assert order.payment.date == date(2026, 7, 18)


def test_items(order):
    rows = [(i.sku, i.description, i.qty, i.unit_net, i.discount_pct, i.vat_pct, i.line_net) for i in order.items]
    assert rows == [
        ("CHR-ERG-01", "Ergonomic Desk Chair", Decimal("2"), Decimal("250.00"), Decimal("10"), Decimal("19"), Decimal("450.00")),
        ("MAT-DESK-02", "Anti-Fatigue Desk Mat", Decimal("3"), Decimal("40.00"), Decimal("0"), Decimal("19"), Decimal("120.00")),
    ]
    assert [product_gross_price(i) for i in order.items] == [Decimal("297.50"), Decimal("47.60")]


def test_totals(order):
    assert (order.net_total, order.vat_total, order.gross_total) == (Decimal("570.00"), Decimal("108.30"), Decimal("678.30"))
