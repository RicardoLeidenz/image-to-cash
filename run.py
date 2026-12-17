"""Fakturama Image-to-Cash: one order image -> saved Order -> linked, paid Invoice.

    python run.py "path/to/order.png" --dry-run   # extract and check only, no UI
    python run.py "path/to/order.png"             # full run against Fakturama

Every run writes runs/<timestamp>/log.txt and its screenshots.
Exit code 0 = done and verified, 2 = stopped for manual review, 1 = error.
"""
import argparse
import logging
import os
import sys
from datetime import datetime

from extract.checks import PAYMENT_CODES, extract, line_net, product_gross_price
from review import ManualReview

log = logging.getLogger("run")


def setup_logging():
    run_dir = os.path.join("runs", datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(run_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.FileHandler(os.path.join(run_dir, "log.txt")), logging.StreamHandler(sys.stdout)],
    )
    return run_dir


def summarize(order):
    d = order.debtor
    log.info("Order %s dated %s (%s)", order.external_ref, order.order_date, order.currency)
    log.info("Debtor %s / %s %s / alias %s", d.company, d.first_name, d.last_name, d.alias)
    log.info("  billing  %s, %s %s, %s", d.billing.street, d.billing.zip, d.billing.city, d.billing.country)
    log.info("  delivery %s, %s, %s %s, %s", d.delivery.name, d.delivery.street, d.delivery.zip, d.delivery.city, d.delivery.country)
    for i in order.items:
        log.info("  item %d %s '%s' qty %s x %s -%s%% VAT %s%% = %s (product gross %s)",
                 i.pos, i.sku, i.description, i.qty, i.unit_net, i.discount_pct, i.vat_pct,
                 line_net(i), product_gross_price(i))
    log.info("Totals net %s VAT %s gross %s", order.net_total, order.vat_total, order.gross_total)
    p = order.payment
    log.info("Payment %s (code %s), %s, %s", p.method, PAYMENT_CODES.get(p.method, "NOT IN MAPPING"), p.status, p.date)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", help="order image (PNG/JPG)")
    parser.add_argument("--dry-run", action="store_true", help="extract and check only; do not touch Fakturama")
    parser.add_argument("--until", type=int, help="stop after this step number (for testing one step at a time)")
    args = parser.parse_args()

    run_dir = setup_logging()
    log.info("Run folder: %s", run_dir)
    try:
        order = extract(args.image)
        log.info("Extraction OK: two OCR reads agree and all totals add up")
        summarize(order)
        if args.dry_run:
            log.info("Dry run: stopping before the UI")
            return 0
        from steps.flow import run_flow  # imported here so --dry-run needs no UI permissions
        run_flow(order, run_dir, until=args.until)
        if args.until is None:
            log.info("DONE: Order and linked Invoice saved and verified")
        return 0
    except ManualReview as stop:
        log.error("STOPPED FOR MANUAL REVIEW: %s", stop)
        log.error("Screenshots and log are in %s", run_dir)
        return 2
    except Exception:
        log.exception("ERROR: unexpected failure; nothing after this point was done")
        log.error("Screenshots and log are in %s", run_dir)
        return 1


if __name__ == "__main__":
    sys.exit(main())
