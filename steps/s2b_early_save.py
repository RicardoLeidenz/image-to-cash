"""Workaround, not in the spec: save the Order once, right after the Debtor
is selected, then check the Order's addresses.

Fakturama 2.2.1 finding: if the Order's address box was clicked and copied
(how we read it back) before the Order was ever saved, the first save fails
inside Fakturama (NullPointerException in DocumentEditor.doSave, logged in
the workspace's Log/Error.log) and nothing is saved. Once the Order has been
saved, reading the box and saving again work normally. So the Order is saved
here, its addresses are verified (spec 2.4), and it is saved again in step 4
(the spec's 4.4).
"""
import logging

from steps import context, s2_debtor
from steps.save import save

log = logging.getLogger("s2b")


def run(order):
    title = save(context.order_tab)
    log.info("Order saved once, before reading its addresses, as %r", title)
    s2_debtor.verify_addresses(order.debtor)
