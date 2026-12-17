"""What later steps need to know about earlier ones during one run."""

# The Order's editor tab as an AX element: its title changes ("New Order",
# then its number after saving), the element stays. Creation branches use it
# to return to the Order.
order_tab = "New Order"

# The Order's number once saved (step 4), for the Documents check in step 5.
order_number = None

# The follow-up Invoice's editor tab, also kept as an AX element.
invoice_tab = "New Invoice"
