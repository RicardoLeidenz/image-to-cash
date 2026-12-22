"""Spec 3.5-3.6: make sure the VAT "VAT <pct>%" exists (Data > VATs).

Spec 3.5: reuse a VAT row only when its Name is exactly "VAT" + the
percentage and its Value is that percentage. A row with that Name but
another Value is a conflict: stop. So is a "VAT..." name that may be the
wanted one cut off or misread ("VAT 1..."): never create a duplicate. Rates with other names (e.g. "MwSt. 19%")
are ignored, even with the same Value. The Value column (e.g. "19.00 %") is
still read and checked, so a rate is never chosen by its name alone.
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


def vat_name(pct):
    return f"VAT {pct.normalize()}%"


def _key(text):
    """Names compare without spaces or case: OCR reads 'VAT 19%' or 'VAT19%'."""
    return "".join((text or "").split()).casefold()


def classify(rows, pct):
    """Split (name, description, value) rows into rows named "VAT <pct>%" with
    Value pct, conflicts, and others with Value pct.

    Conflicts: that name with another Value, or a "VAT..." name that is not
    exactly it while its Value is pct or unreadable. The list cuts names off
    ("VAT 1...") and OCR misreads "%", so such a row may be the wanted one:
    creating another would duplicate it."""
    want = _key(vat_name(pct))
    exact, conflicts, others = [], [], []
    for name, desc, value in rows:
        if _key(name) == want:      # value None: unreadable, never assumed right
            (exact if value == pct else conflicts).append((name, desc, value))
        elif _key(name).startswith("vat") and value in (pct, None):
            conflicts.append((name, desc, value))
        elif value == pct:
            others.append((name, desc, value))
    return exact, conflicts, others


def _read_rows():
    """Every VAT row as (name, description, value); value None when unreadable."""
    shot, texts, header = data_list.set_filter(LIST, "")     # no filter: see every rate
    name_x = data_list.column_x(shot, texts, header, "Name")
    desc_x = data_list.column_x(shot, texts, header, "Description")
    out = []
    for row in data_list.rows(shot, header, texts):
        value = [t for t in row if PERCENT.match(t.text.strip())]
        name = " ".join(t.text for t in row if name_x - 10 <= t.x < desc_x - 10)
        if len(value) != 1:
            log.warning("VAT row %r: %d percent values read %s", name, len(value), [t.text for t in row])
            out.append((name.strip(), "", None))
            continue
        desc = " ".join(t.text for t in row if desc_x - 10 <= t.x < value[0].x - 10)
        out.append((name.strip(), desc.strip(), grid.to_decimal(value[0].text)))
    return out, shot, header


def _matching(pct):
    rows, shot, header = _read_rows()
    exact, conflicts, others = classify(rows, pct)
    log.info("VAT list %s: named %r with %s%%: %s; conflicts: %s; other names with %s%% (ignored): %s",
             rows, vat_name(pct), pct, exact, conflicts, pct, others)
    if conflicts:
        raise ManualReview(f"{vat_name(pct)}: rows with that name and another value, or a VAT name "
                           f"that may be it cut off or misread: {conflicts}")
    return exact, shot, header


def ensure_vat(pct: Decimal):
    found, shot, header = _matching(pct)
    if not found:
        name = vat_name(pct)
        log.info("no VAT named %r with %s%%, creating it", name, pct)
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
        raise ManualReview(f"{vat_name(pct)}: {len(found)} rates have this name and value: {found}")
    name, desc, _ = found[0]
    shown = desc or name
    if shown.endswith("..") or shown.endswith("…"):
        raise ManualReview(f"VAT {pct}%: its name is cut off in the list ({shown!r}), cannot choose it safely")
    return shown
