"""Spec 3.4-3.11: make sure the VAT exists, then create the Product. Built in block 6."""
from review import ManualReview


def create_product(item):
    raise ManualReview(f"Product {item.sku} does not exist and the creation branch is not built yet")
