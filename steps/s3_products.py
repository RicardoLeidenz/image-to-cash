"""Spec section 3: for every item, in source order, select or create the Product,
then complete its line.

3.2 Click the upper product-selection icon beside Items (never the green +).
3.3 Search the exact SKU. One exact Product -> select + OK. Conflicts -> review.
    None -> Cancel, create (3.4-3.12, block 6), select it again.
3.13-3.16 Set Qty, U.Price (the image's price wins), Discount; confirm VAT and
    that line Price = qty x unit net x (1 - discount/100).

Finding (Fakturama 2.2.1): when the search leaves exactly ONE product, the
dialog accepts it by itself and closes. So after every search we check: if the
dialog closed, the Order must have exactly one more line and its Item No. must
equal the SKU exactly, otherwise the run stops.
"""
import logging
import time

from driver import app, form, grid, icon_find, input as inp, screen, table
from extract.checks import line_net
from review import ManualReview

log = logging.getLogger("s3")
COLUMNS = ["Item No.", "Name", "Description", "Stock", "Price", "VAT"]


def grid_snapshot(name):
    shot = screen.capture(name=name)
    return shot, grid.grid_texts(shot)


def item_no_of_line(row):
    """Read a line's Item No. exactly, through the clipboard."""
    shot, texts = grid_snapshot(f"line{row}_itemno")
    return grid.read_cell(grid.cell_point(shot, texts, "Item No.", row))


def try_select(item):
    """Add the Product with this exact SKU as a new line. Returns its line number, or None if no such Product."""
    shot, texts = grid_snapshot("before_product_pick")
    lines_before = grid.line_count(texts)
    point, score = icon_find.find_near(shot, form.label(texts, "Items"), "select_product")
    log.info("Product-selection icon found beside Items (match %.2f); order has %d line(s)", score, lines_before)
    inp.click(*point)
    win = table.dialog("Select a product")
    _search_allowing_autoclose(win, item.sku)

    if "Select a product" not in app.window_titles():
        # Fakturama accepted the single search result by itself: verify it.
        inp.key("escape")          # close the Qty editor it opens on the new line
        time.sleep(0.3)
        return _verify_new_line(item, lines_before, how="auto-selected (single search result)")

    rows = table.read_rows(win, "Item No.", "Item No.", COLUMNS, align="left")
    log.info("Product search '%s': %s", item.sku, [r.cells.get("Item No.") for r in rows])
    exact = [r for r in rows if r.cells.get("Item No.", "").strip() == item.sku]
    if len(exact) > 1:
        table.cancel(win)
        raise ManualReview(f"{len(exact)} Products have Item No. {item.sku}: ambiguous")
    if not exact:
        table.cancel(win)
        log.info("No Product with Item No. %s: creation branch", item.sku)
        return None
    table.choose(win, exact[0])
    inp.key("escape")
    time.sleep(0.3)
    return _verify_new_line(item, lines_before, how="selected")


def _search_allowing_autoclose(win, text):
    """Like table.search, but the dialog may close by itself (single result)."""
    table.focus_dialog(win)
    field = app.find_one(role="AXTextField", root=win)
    x, y, w, h = app.frame(field)
    inp.click(x + w / 2, y + h / 2)
    time.sleep(0.2)
    from driver import clipboard

    clipboard.paste_replace(text)
    time.sleep(1.2)


def _verify_new_line(item, lines_before, how):
    shot, texts = grid_snapshot("after_product_pick")
    lines_after = grid.line_count(texts)
    if lines_after != lines_before + 1:
        raise ManualReview(f"Expected one new line after picking {item.sku}; lines went {lines_before} -> {lines_after}")
    row = lines_after
    got = item_no_of_line(row)
    if got != item.sku:
        raise ManualReview(f"Line {row} has Item No. {got!r}, not {item.sku!r}: remove it and check the Products")
    log.info("Product %s %s as line %d (Item No. read back %r)", item.sku, how, row, got)
    return row


def complete_line(row, item):
    """3.13-3.16: Qty, U.Price, Discount set and read back; VAT and line Price confirmed."""
    grid.set_and_verify("Qty.", row, str(item.qty))
    grid.set_and_verify("U.Price", row, f"{item.unit_net:.2f}")
    # Fakturama shows a line discount as negative ("-10.00 %"): compare the size
    grid.set_and_verify("Discount", row, str(item.discount_pct), same=lambda got, want: abs(got) == abs(want))
    shot, texts = grid_snapshot(f"line{row}_check")
    vat_cells, _ = grid.column_cells(texts, "VAT")
    price_cells, _ = grid.column_cells(texts, "Price")
    vat_text = vat_cells[row - 1].text
    if f"{item.vat_pct.normalize()}" not in vat_text:
        raise ManualReview(f"Line {row} VAT shows {vat_text!r}, expected {item.vat_pct}%")
    price = grid.to_decimal(price_cells[row - 1].text)
    if price != line_net(item):
        raise ManualReview(f"Line {row} Price shows {price_cells[row - 1].text!r}, expected {line_net(item)}")
    log.info("Line %d complete: %s qty %s x %s -%s%% VAT %r = %s", row, item.sku, item.qty, item.unit_net,
             item.discount_pct, vat_text, price)


def run(order):
    for item in order.items:
        row = try_select(item)
        if row is None:
            from steps.create_product import create_product   # block 6
            create_product(item)
            row = try_select(item)
            if row is None:
                raise ManualReview(f"New Product {item.sku} was saved but cannot be selected from the Order")
        complete_line(row, item)
