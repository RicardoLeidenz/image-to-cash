"""Spec 3.4-3.11: make sure the VAT exists, then create the Product.

Product fields: Item Number = SKU, Name = Description = the image's text,
Price (gross) = unit net x (1 + VAT) (spec 3.9: no discount), cost price
0.00, Stock 0.00. The VAT is chosen BEFORE the gross price: the editor keeps
the net price, so changing the VAT afterwards would change the gross shown.
After saving, the caller selects the product back from the Order: that
reselection decides whether the save worked (plan).
"""
import logging
import time

from driver import app, form, grid, input as inp
from extract.checks import product_gross_price
from steps import context
from steps.save import save
from steps.vat import ensure_vat

log = logging.getLogger("create_product")


def _same_money(got, want):
    return grid.to_decimal(got) == grid.to_decimal(want)


def create_product(item):
    vat_shown = ensure_vat(item.vat_pct)
    gross = product_gross_price(item)

    nav = app.find_one(role="AXStaticText", name="New product")   # navigation panel entry
    x, y, w, h = app.frame(nav)
    inp.click(x + w / 2, y + h / 2)
    form.wait_for_tab("New product")
    time.sleep(0.8)
    form.show_tab("New product")

    form.set_text("Item Number", item.sku)
    form.set_text("Name", item.description, near="Item Number")
    form.set_text("Description", item.description, multiline=True, near="Item Number")
    form.choose_popup_by_typing("VAT", "", vat_shown, what="Product VAT", near="Stock")
    form.set_text("Price (gross)", f"{gross:.2f}", same=_same_money, what="Price (gross)")
    form.set_text("cost price (net)", "0.00", same=_same_money, what="cost price")
    form.set_text("Stock", "0.00", same=_same_money)

    save("New product")
    log.info("Product %s created (gross %s, VAT %s)", item.sku, gross, vat_shown)
    form.show_tab(context.order_tab)    # back to the Order, where s3_products selects it
