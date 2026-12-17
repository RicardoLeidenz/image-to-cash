"""The checks must stop bad data before the UI. No image or Fakturama needed."""
from datetime import date
from decimal import Decimal as D

import pytest

from extract.checks import check_arithmetic, check_required, cross_check, line_net, product_gross_price
from extract.model import Address, Debtor, Item, OrderData, Payment
from extract.parse import parse_address, split_contact, to_date
from review import ManualReview


def make_order(**changes):
    addr = Address(name="Northstar Office GmbH", street="Friedrichstrasse 88", zip="10117", city="Berlin", country="Germany")
    order = OrderData(
        external_ref="WEB-2026-0714-A17",
        order_date=date(2026, 7, 14),
        currency="EUR",
        debtor=Debtor(company="Northstar Office GmbH", first_name="Marta", last_name="Klein", alias="NORTHSTAR-BERLIN",
                      email="marta.klein@example.test", phone="+49 30 5550 1420", source_customer_id="CUST-1007",
                      billing=addr, delivery=addr),
        payment=Payment(method="Bank Transfer", status="PAID", date=date(2026, 7, 18)),
        items=[
            Item(pos=1, sku="CHR-ERG-01", description="Ergonomic Desk Chair", qty=D("2"), unit="pcs",
                 unit_net=D("250.00"), discount_pct=D("10"), vat_pct=D("19"), line_net=D("450.00")),
            Item(pos=2, sku="MAT-DESK-02", description="Anti-Fatigue Desk Mat", qty=D("3"), unit="pcs",
                 unit_net=D("40.00"), discount_pct=D("0"), vat_pct=D("19"), line_net=D("120.00")),
        ],
        net_total=D("570.00"), vat_total=D("108.30"), gross_total=D("678.30"),
    )
    return order.model_copy(update=changes)


def test_valid_order_passes():
    order = make_order()
    check_required(order)
    check_arithmetic(order)


def test_line_net_and_gross_price():
    chair = make_order().items[0]
    assert line_net(chair) == D("450.00")
    assert product_gross_price(chair) == D("297.50")   # discount not applied to the master price


def test_gross_price_rounds_half_up():
    item = make_order().items[0].model_copy(update={"unit_net": D("10.05"), "vat_pct": D("7")})
    assert product_gross_price(item) == D("10.75")      # 10.7535 -> 10.75


def test_wrong_printed_line_net_stops():
    order = make_order()
    order.items[0] = order.items[0].model_copy(update={"line_net": D("500.00")})  # discount ignored
    with pytest.raises(ManualReview, match="line net"):
        check_arithmetic(order)


def test_wrong_vat_total_stops():
    with pytest.raises(ManualReview, match="VAT total"):
        check_arithmetic(make_order(vat_total=D("108.31")))


def test_wrong_gross_total_stops():
    with pytest.raises(ManualReview, match="gross total"):
        check_arithmetic(make_order(gross_total=D("678.00")))


def test_paid_without_date_stops():
    with pytest.raises(ManualReview, match="payment date"):
        check_required(make_order(payment=Payment(method="Bank Transfer", status="PAID", date=None)))


def test_unpaid_without_date_is_fine():
    check_required(make_order(payment=Payment(method="Bank Transfer", status="UNPAID", date=None)))


def test_duplicate_sku_stops():
    order = make_order()
    order.items[1] = order.items[1].model_copy(update={"sku": "CHR-ERG-01"})
    with pytest.raises(ManualReview, match="duplicate SKU"):
        check_required(order)


def test_two_reads_must_agree():
    other = make_order()
    other.items[0] = other.items[0].model_copy(update={"qty": D("8")})   # e.g. "3" misread as "8"
    with pytest.raises(ManualReview, match="disagree"):
        cross_check(make_order(), other)


def test_ambiguous_contact_name_stops():
    assert split_contact("Marta Klein") == ("Marta", "Klein")
    with pytest.raises(ManualReview):
        split_contact("Anna Maria Schmidt")


def test_address_needs_zip_and_city():
    assert parse_address(["X GmbH", "Street 1", "10117 Berlin", "Germany"], "Billing").zip == "10117"
    with pytest.raises(ManualReview):
        parse_address(["X GmbH", "Street 1", "Berlin", "Germany"], "Billing")


def test_dates_must_be_iso():
    assert to_date("2026-07-14", "d") == date(2026, 7, 14)
    with pytest.raises(ManualReview):
        to_date("14.07.2026", "d")
    with pytest.raises(ManualReview):
        to_date("2026-02-30", "d")
