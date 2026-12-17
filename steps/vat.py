"""Spec 3.5-3.6: make sure a VAT with the item's percentage exists (Data > VATs).

plan: "VAT verified by percentage, not just name". The list is read
row by row and matched on the Value column (e.g. "19.00 %"), not on a name.
Returns the text the product's VAT pop-up shows for it: the Description,
or the Name when the Description is empty.
"""
import logging
import re
import time
from decimal import Decimal

from driver import form, grid
from review import ManualReview
from steps import data_list
from steps.save import save

log = logging.getLogger("vat")
LIST = "VATs"
PERCENT = re.compile(r"^-?\d+(\.\d+)?\s*%$")


def _matching(pct):
    """VAT rows whose Value equals pct, as (name, description) pairs."""
    shot, texts, header = data_list.set_filter(LIST, "")     # no filter: see every rate
    name_x = data_list.column_x(texts, header, "Name")
    desc_x = data_list.column_x(texts, header, "Description")
    out = []
    for row in data_list.rows(shot, header):
        value = [t for t in row if PERCENT.match(t.text.strip())]
        if len(value) != 1 or grid.to_decimal(value[0].text) != pct:
            continue
        name = " ".join(t.text for t in row if name_x - 10 <= t.x < desc_x - 10)
        desc = " ".join(t.text for t in row if desc_x - 10 <= t.x < value[0].x - 10)
        out.append((name.strip(), desc.strip()))
    log.info("VATs with value %s%%: %s", pct, out)
    return out, shot, header


def ensure_vat(pct: Decimal):
    found, shot, header = _matching(pct)
    if not found:
        name = f"VAT {pct.normalize()}%"
        log.info("no VAT with %s%%, creating %r", pct, name)
        data_list.press_add(shot, header)
        form.wait_for_tab("TAX Rate")
        time.sleep(0.8)
        form.set_text("Name", name, what="VAT name", near="Category")
        form.set_text("Description", name, what="VAT description", near="Category")
        form.set_text("Value", str(pct.normalize()), what="VAT value",
                      same=lambda got, want: grid.to_decimal(got) == pct)
        save("TAX Rate")
        found, _, _ = _matching(pct)          # the list decides
    if len(found) != 1:
        raise ManualReview(f"VAT {pct}%: {len(found)} rates have this value: {found}")
    name, desc = found[0]
    shown = desc or name
    if shown.endswith("..") or shown.endswith("…"):
        raise ManualReview(f"VAT {pct}%: its name is cut off in the list ({shown!r}), cannot choose it safely")
    return shown
