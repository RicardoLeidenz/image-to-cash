"""The whole Order-first flow, one step after the other.

Each step raises ManualReview if it cannot verify its own result, so the next
step only starts after the previous one is proven.
"""
import logging

from driver import app, clipboard, screen
from steps import s0_guard, s1_open_order, s2_debtor, s2b_early_save, s3_products, s4_save_order, s5_invoice

log = logging.getLogger("flow")

STEPS = [
    ("0 guard: no earlier order with this Cust.Ref.", s0_guard.run),
    ("1 open New Order: date, Cust.Ref., Net", s1_open_order.run),
    ("2 select or create the Debtor", s2_debtor.run),
    ("2b save the Order once (Fakturama workaround), then check its addresses", s2b_early_save.run),
    ("3 select or create each Product, complete its line", s3_products.run),
    ("4 check totals, save the Order, prove it, open the follow-up Invoice", s4_save_order.run),
    ("5 confirm the Invoice, make it paid, save and prove it", s5_invoice.run),
]


def run_flow(order, run_dir, until=None):
    app.check_permissions()
    app.activate()
    screen.OUT_DIR = run_dir
    with clipboard.Preserved():          # the user's clipboard is restored afterwards
        for number, (title, step) in enumerate(STEPS):
            log.info("=== Step %s", title)
            try:
                step(order)
            except Exception:
                # leave Fakturama as a person would find it: a maximized
                # Documents panel would start the next run in an odd layout
                try:
                    s0_guard.restore_documents()
                except Exception as e:
                    log.warning("could not restore the Documents panel: %s", e)
                raise
            if until is not None and number >= until:
                log.info("Stopping after step %d as requested (--until)", number)
                return
