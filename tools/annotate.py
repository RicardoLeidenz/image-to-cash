"""Make the annotated screenshots in docs/screenshots/ from one run folder.

    .venv/bin/python tools/annotate.py runs/<timestamp>

Each picture: the run's own screenshot, the values that matter boxed in red
(found by OCR, like the run finds them), a caption bar at the bottom. The
window title bar is blanked: it shows the local workspace path.
"""
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from driver import grid, ocr_find  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "screenshots")

# (screenshot in the run folder, output name, caption, texts to box)
# A text is boxed wherever OCR finds it exactly; "~text" boxes texts containing it;
# "^text" boxes only the topmost exact match; "@Header" boxes the first row under that list column (its text can be too small to OCR).
SHOTS = [
    ("005_editor_fits.png", "01_narrow_window_cut_off.png",
     "Step 1: in a narrow window Fakturama cuts off the editor (no Price column, no follow-up panel). "
     "The run notices and enlarges the window once.",
     ["^Discount"]),
    ("014_order_addresses.png", "02_order_header.png",
     "Step 1: Order date, Cust.Ref. and Net set and read back; With VAT kept. Order No. left as proposed.",
     ["Jul 14, 2026", "WEB-2026-0714-A17", "Net", "With VAT", "P0000002"]),
    ("047_address_type.png", "03_new_debtor_delivery_address.png",
     "Step 2: no Debtor found, so one is created. Billing and delivery differ: a second address "
     "with the Delivery role.",
     ["Northstar Office Warehouse", "Beusselstrasse 44", "~Delivery addr", "Marta", "Klein"]),
    ("059_address_tab.png", "04_order_addresses_checked.png",
     "Step 2b: the Order is saved once (as PO000002), then each address box is copied (here: Invoice addr.) "
     "and compared with the image.",
     ["~Friedrichstrasse 88", "~Northstar Office GmbH", "Invoice addr.", "Delivery addr.", "~PO000002"]),
    ("103_Reopened Order_lines.png", "05_order_lines.png",
     "Steps 3-4: both lines (Products created, Qty / U.Price / Discount read back cell by cell); "
     "here the saved Order reopened, line prices and totals read again.",
     ["$450.00", "$120.00", "-10.00 %", "~CHR-ERG", "~MAT-DES", "$570.00", "$108.30", "$678.30"]),
    ("098_Order_totals.png", "06_order_totals.png",
     "Step 4: totals read from the screen and compared with the image before saving.",
     ["$570.00", "$108.30", "$678.30", "Free of shipping costs"]),
    ("101_documents_search.png", "07_documents_order.png",
     "Step 4: Data > Documents, searched by Cust.Ref.: exactly one Order. It is then closed, "
     "reopened from here and read again.",
     ["~WEB-2026-0714", "@Document", "~Orders"]),
    ("104_follow_up.png", "08_follow_up_invoice.png",
     "Step 4: the Invoice is created from the Order's 'Create a follow-up document' panel.",
     ["Create a follow-up document"]),
    ("113_set_Value.png", "09_invoice_paid.png",
     "Step 5: Bank Transfer chosen, 'paid' ticked, payment date and value set and read back.",
     ["paid", "Jul 18, 2026", "~$678.30", "~Bank Tra"]),
    ("118_documents_search.png", "10_documents_invoice.png",
     "Step 5: the Invoice is listed exactly once; the Order is still listed under Orders.",
     ["~WEB-2026-0714", "@Document", "~Invoices"]),
    ("127_payment_readback.png", "11_reopened_invoice_paid.png",
     "Step 5: the Invoice reopened from Documents still reads paid: Bank Transfer, Jul 18, 2026, 678.30.",
     ["paid", "Jul 18, 2026", "~$678.30", "~INV000002"]),
]

RED = (40, 40, 220)


def hits(texts, wanted):
    if wanted.startswith("^"):
        found = sorted((t for t in texts if t.text.strip() == wanted[1:]), key=lambda t: t.y)
        return found[:1]
    if wanted.startswith("~"):
        found = [t for t in texts if wanted[1:] in t.text]
    else:
        found = [t for t in texts if t.text.strip() == wanted]
    # a line and its own words overlap: keep the outer boxes only
    keep = []
    for t in sorted(found, key=lambda t: -t.w * t.h):
        if not any(k.x <= t.cx <= k.right and k.y <= t.cy <= k.y + k.h for k in keep):
            keep.append(t)
    return keep


def annotate(run_dir, src, dst, caption, wanted):
    path = os.path.join(run_dir, src)
    img = cv2.imread(path)
    texts = ocr_find.dedupe(ocr_find.read(path, words=True) + ocr_find.read_upscaled(path, words=True))
    title_h = int(img.shape[0] * 0.025)
    img[:title_h, :] = img[title_h + 2, 5]          # blank the title bar (workspace path)
    missing = []
    big = None
    for w in wanted:
        if w.startswith("@"):
            left, right, header = grid.column_span(texts, w[1:])
            top = header.y + header.h
            cv2.rectangle(img, (int(left - 6), int(top)), (int(right), int(top + 1.4 * header.h)), RED, 4)
            continue
        found = hits(texts, w)
        if not found:      # small text (e.g. the Documents list) reads better enlarged
            big = big or ocr_find.read_upscaled(path, None, 3, words=True)
            found = hits(big, w)
        if not found:
            missing.append(w)
        for t in found:
            pad = 6
            cv2.rectangle(img, (int(t.x - pad), int(t.y - pad)), (int(t.right + pad), int(t.y + t.h + pad)), RED, 4)
    # caption bar, wrapped to the picture's width
    font, size, weight = cv2.FONT_HERSHEY_SIMPLEX, 1.1, 2
    lines = [""]
    for word in caption.split():
        trial = (lines[-1] + " " + word).strip()
        if cv2.getTextSize(trial, font, size, weight)[0][0] > img.shape[1] - 40:
            lines.append(word)
        else:
            lines[-1] = trial
    bar = 30 + 45 * len(lines)
    out = cv2.copyMakeBorder(img, 0, bar, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    for i, line in enumerate(lines):
        cv2.putText(out, line, (20, img.shape[0] + 50 + 45 * i), font, size, (30, 30, 30), weight, cv2.LINE_AA)
    out = cv2.resize(out, (out.shape[1] // 2, out.shape[0] // 2), interpolation=cv2.INTER_AREA)
    cv2.imwrite(os.path.join(OUT, dst), out)
    print(dst, "missing: " + ", ".join(missing) if missing else "")


def main():
    run_dir = sys.argv[1]
    os.makedirs(OUT, exist_ok=True)
    for src, dst, caption, wanted in SHOTS:
        annotate(run_dir, src, dst, caption, wanted)


if __name__ == "__main__":
    main()
