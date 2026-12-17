"""Spec 2.5-2.11: create the Debtor (and its Payment Method) in a new tab.

Order of work:
  1. Payment method first (the Debtor editor only lists methods that existed
     when it opened).
  2. New Contact -> "New Debtor" tab: company, names, e-mail, phone.
  3. Main address = billing address, address type "Invoice addr.".
  4. If delivery differs: "+" adds a second address, type "Delivery addr.".
     (The spec's 2.8 only covers identical addresses; this image needs two.)
  5. Miscellaneous: alias, discount 0, Net, payment method.
  6. Save once. The Order tab then selects the new Debtor back (s2_debtor).
"""
import logging
import time
from decimal import Decimal

from driver import app, form, grid, icon_find, input as inp, ocr_find
from review import ManualReview
from steps.payment_method import ensure_payment_method
from steps import context
from steps.save import save

log = logging.getLogger("create_debtor")


def _open_new_contact():
    nav = app.find_one(role="AXStaticText", name="New Contact")   # navigation panel entry
    x, y, w, h = app.frame(nav)
    inp.click(x + w / 2, y + h / 2)
    title = form.wait_for_tab("New Debtor")
    time.sleep(0.8)
    form.show_tab("New Debtor")
    return title


def _fill_address(address, with_name):
    if with_name:
        form.set_text("additional name", address.name)
    form.set_text("Street", address.street)
    form.set_text("ZIP - City", address.zip, what="ZIP")
    form.set_text("ZIP - City", address.city, tabs=1, what="City")
    form.choose_popup_by_typing("Country", "", address.country)


def _set_address_type(role):
    """The ▶ button right of 'address type' opens a small window with one
    checkbox per role; those checkboxes are in the accessibility tree."""
    for attempt in range(1, 4):
        shot, texts, lbl = form.snap_label("address_type", "address type")
        # read back through the clipboard: OCR misreads the field while its text is selected
        if form.read_field(form.field_point(shot, lbl)) == role:
            log.info("address type = %r (read back)", role)
            return
        point, score = icon_find.find_near(shot, lbl, "combo_arrow", above=1, below=1, left=0, right=12)
        inp.click(*point)
        time.sleep(0.7)
        popups = [w for w in app.ax_get(app.ax_root(), "AXWindows") or [] if app.ax_name(w) == ""]
        if len(popups) != 1:
            raise ManualReview(f"Address type: expected one pop-up window, found {len(popups)}")
        for box in app.find(role="AXCheckBox", root=popups[0]):
            want = 1 if app.ax_name(box) == role else 0
            if app.ax_get(box, "AXValue") != want:     # tick ours, untick the others
                app.press(box)
                time.sleep(0.2)
        inp.key("escape")
        time.sleep(0.5)
    raise ManualReview(f"Address type: could not set {role!r}")


def _add_address_tab():
    shot, texts = form.snap("add_address")
    point, score = icon_find.find_near(shot, form.label(texts, "Main address"), "add_address",
                                       above=1, below=1, left=0, right=25)
    inp.click(*point)
    time.sleep(1.0)
    # the inner address tabs are not in the accessibility tree: read back by OCR
    shot, texts = form.snap("address_added")
    tabs = ocr_find.find(texts, "additional address", exact=False)
    if not tabs:
        raise ManualReview("The '+' did not add an 'additional address' tab")
    log.info("added address tab %r", tabs[0].text)


def _open_inner_tab(name, near):
    shot, texts = form.snap(f"tab_{name}")
    tab = form.label(texts, name, near=near)
    inp.click(*shot.to_screen(tab.cx, tab.cy))
    time.sleep(0.8)


def create_debtor(order):
    debtor = order.debtor
    ensure_payment_method(order.payment.method)

    _open_new_contact()
    form.set_text("Company", debtor.company, multiline=True)
    form.set_text("First Name Last Name", debtor.first_name, what="First name")
    form.set_text("First Name Last Name", debtor.last_name, tabs=1, what="Last name")

    # main address: billing
    _fill_address(debtor.billing, with_name=False)
    form.set_text("E-Mail", debtor.email)
    form.set_text("Telephone", debtor.phone)
    _set_address_type("Invoice addr.")

    if not debtor.same_addresses:
        _add_address_tab()
        _fill_address(debtor.delivery, with_name=debtor.delivery.name != debtor.company)
        _set_address_type("Delivery addr.")

    _open_inner_tab("Miscellaneous", near="Notice")
    form.set_text("Alias name", debtor.alias)
    form.set_text("Discount", "0", same=lambda got, want: grid.to_decimal(got) == Decimal(0),
                  what="Debtor discount")
    form.choose_popup("Net or Gross", options=["---", "Net", "Gross"], wanted="Net", what="Debtor Net or Gross")
    form.choose_popup_by_typing("Payment", "", order.payment.method, what="Debtor payment")

    save("New Debtor")
    log.info("Debtor %s created", debtor.company)
    form.show_tab(context.order_tab)    # back to the Order, where s2_debtor selects the new Debtor
