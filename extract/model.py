"""The data extracted from one order image.

Money and percentages are Decimal, never float, so 0.1 + 0.2 is exactly 0.3.
"""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class Address(BaseModel):
    name: str          # first line: company or site name
    street: str
    zip: str
    city: str
    country: str


class Debtor(BaseModel):
    company: str
    first_name: str
    last_name: str
    alias: str
    email: str
    phone: str
    source_customer_id: str   # shown on the image; NOT typed (Fakturama keeps its own ID)
    billing: Address
    delivery: Address

    @property
    def same_addresses(self):
        return self.billing == self.delivery


class Item(BaseModel):
    pos: int
    sku: str
    description: str
    qty: Decimal
    unit: str
    unit_net: Decimal
    discount_pct: Decimal
    vat_pct: Decimal
    line_net: Decimal  # as printed on the image


class Payment(BaseModel):
    method: str
    status: str               # e.g. PAID
    date: date | None         # required when PAID

    @property
    def is_paid(self):
        return self.status.upper() == "PAID"


class OrderData(BaseModel):
    external_ref: str
    order_date: date
    currency: str
    debtor: Debtor
    payment: Payment
    items: list[Item]
    net_total: Decimal        # as printed
    vat_total: Decimal
    gross_total: Decimal
    shipping: Decimal = Decimal("0.00")   # the image has no shipping: free / 0.00
    order_discount_pct: Decimal = Decimal("0")
