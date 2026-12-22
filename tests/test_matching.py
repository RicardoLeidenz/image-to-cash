"""VAT reuse (spec 3.5) and Debtor picker rows, without the GUI."""
from decimal import Decimal as D
from types import SimpleNamespace

from extract.model import Address, Debtor
from steps import s2_debtor, vat


def test_vat_exact_name_and_value():
    rows = [("Tax-free", "", D("0")), ("VAT 19%", "VAT 19%", D("19")), ("MwSt. 19%", "", D("19"))]
    exact, conflicts, others = vat.classify(rows, D("19"))
    assert exact == [rows[1]] and conflicts == [] and others == [rows[2]]


def test_vat_other_names_never_reused():
    exact, conflicts, others = vat.classify([("MwSt. 19%", "", D("19"))], D("19"))
    assert exact == [] and conflicts == []          # -> a "VAT 19%" is created


def test_vat_same_name_other_value_is_conflict():
    _, conflicts, _ = vat.classify([("VAT 19%", "", D("16"))], D("19"))
    assert conflicts


def test_vat_unreadable_value_on_wanted_row_is_conflict():
    exact, conflicts, _ = vat.classify([("VAT19%", "", None)], D("19"))
    assert exact == [] and conflicts


def test_vat_cut_off_or_misread_name_is_conflict_not_created_again():
    for name, value in (("VAT 1...", D("19")), ("VAT 19°/o", D("19")), ("VAT 1...", None)):
        exact, conflicts, _ = vat.classify([(name, "", value)], D("19"))
        assert exact == [] and conflicts, name
    # another VAT rate with its own value is left alone
    _, conflicts, _ = vat.classify([("VAT 7%", "", D("7"))], D("19"))
    assert conflicts == []


def test_vat_name_ignores_spacing_and_case_only():
    exact, _, _ = vat.classify([("vat19 %", "", D("19.00"))], D("19.00"))
    assert len(exact) == 1
    exact, _, _ = vat.classify([("VAT 7%", "", D("19"))], D("19"))
    assert exact == []


def _debtor(delivery_zip="50679", delivery_city="Koeln"):
    bill = Address(name="Rheinblick Studio GmbH", street="Hohe Strasse 51", zip="50667", city="Koeln", country="DE")
    dlv = Address(name="Rheinblick Studio Lager", street="Deutzer Freiheit 7", zip=delivery_zip,
                  city=delivery_city, country="DE")
    return Debtor(company="Rheinblick Studio GmbH", first_name="Lena", last_name="Hoffmann", alias="",
                  email="", phone="", source_customer_id="CUST-1020", billing=bill, delivery=dlv)


def _row(zip_, kind):
    return SimpleNamespace(cells={"No.": "1 CUST000003", "First Name": "Lena", "Name": "Hoffmann",
                                  "Company": "Rheinblick S...", "ZIP": zip_, "City": "Koeln",
                                  "address type": kind})


def test_picker_billing_row():
    exact, conflicts = s2_debtor.classify([_row("50667", "BILLING")], _debtor())
    assert len(exact) == 1 and not conflicts


def test_picker_delivery_row_compared_with_delivery_address():
    for kind in ("DELIVERY", "Delivery addr."):
        exact, conflicts = s2_debtor.classify([_row("50679", kind)], _debtor())
        assert len(exact) == 1 and not conflicts, kind
    exact, conflicts = s2_debtor.classify([_row("50667", "DELIVERY")], _debtor())
    assert not exact and conflicts


def test_picker_invoice_label_and_noisy_type():
    exact, _ = s2_debtor.classify([_row("50667", "Invoice addr.")], _debtor())
    assert len(exact) == 1
    exact, _ = s2_debtor.classify([_row("50667", "BILLING AIl...IA. ...11")], _debtor())
    assert len(exact) == 1


def test_lone_word_touching_a_divider_is_kept():
    from driver.ocr_find import Text
    from driver.table import _assign
    centres = [("First Name", 1224), ("Name", 1361), ("Company", 1508)]
    row = [Text("Lena", 1136, 390, 53, 20), Text("Hoffmann", 1283, 390, 110, 20)]
    assert _assign(row, centres)["Name"] == "Hoffmann"
