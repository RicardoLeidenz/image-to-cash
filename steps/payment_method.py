"""Spec 2.9-2.10: make sure the Payment Method exists (Data > terms of payment).

Must run BEFORE the New Debtor editor is opened: that editor loads its
payment list when it opens and does not see a method created later.
The method gets Name = Description = the image's method ("Bank Transfer"),
because the Debtor and Invoice pop-ups show the Description.

The list's names are cut off and read badly ("bank Iran..."), so the
list's own Search filter does the matching and we count the rows left.
"""
import logging
import time

from driver import form
from extract.checks import PAYMENT_CODES
from review import ManualReview
from steps import data_list
from steps.save import save

log = logging.getLogger("payment")
LIST = "terms of payment"


def _count(method):
    shot, texts, header = data_list.set_filter(LIST, method)
    count = len(data_list.rows(shot, header, texts))
    log.info("%s rows matching %r: %d", LIST, method, count)
    return count, shot, header


def ensure_payment_method(method):
    if method not in PAYMENT_CODES:
        raise ManualReview(f"Payment method {method!r} has no known payment code")
    count, shot, header = _count(method)
    if count > 1:
        raise ManualReview(f"Payment method {method!r}: {count} rows match in {LIST}")
    if count == 1:
        log.info("payment method %r exists", method)
        return

    log.info("payment method %r missing, creating it", method)
    data_list.press_add(shot, header)
    form.wait_for_tab("New Term of Payment")
    time.sleep(0.8)
    form.set_text("Name", method, what="Payment name", near="Account")
    form.set_text("Description", method, what="Payment description", near="Account")
    # the label is an untranslated key, "!editorPaymentPaymentcode!": match it by substring
    form.choose_popup_by_typing("~PaymentPaymentcode", "", PAYMENT_CODES[method], what="Payment code")
    # Cash discount 0% is the default; days set and read back
    form.set_text("Discount Days", "0", what="Discount Days")
    form.set_text("Net Days", "0", what="Net Days")
    save("Term of Payment")

    count, _, _ = _count(method)    # the list decides
    if count != 1:
        raise ManualReview(f"Payment method {method!r} saved, but {count} rows match in {LIST}")
    log.info("payment method %r created and listed", method)
