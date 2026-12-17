"""Spec 2.5-2.11: create the Debtor (and its Payment Method) in a new tab. Built in block 6."""
from review import ManualReview


def create_debtor(order):
    raise ManualReview(f"Debtor {order.debtor.company} does not exist and the creation branch is not built yet")
