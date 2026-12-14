from .discounts import percent_off_cents


class Cart:
    def __init__(self):
        self.lines = {}  # sku -> (item, qty)
        self.discount_pct = 0

    def add(self, item, qty=1):
        if qty <= 0:
            raise ValueError("qty must be positive")
        current = self.lines.get(item.sku, (item, 0))[1]
        self.lines[item.sku] = (item, qty)

    def remove(self, sku):
        del self.lines[sku]

    def set_discount(self, pct):
        self.discount_pct = pct

    def item_count(self):
        return sum(qty for _, qty in self.lines.values())

    def subtotal_cents(self):
        return sum(item.price_cents * qty for item, qty in self.lines.values())

    def total_cents(self):
        subtotal = self.subtotal_cents()
        return subtotal - percent_off_cents(subtotal, self.discount_pct)

    def summary(self):
        return f"{self.item_count()} items, total ${self.total_cents() / 100:.2f}"
