# Hidden checks, copied in only after the agent finishes.
import pathlib, re, unittest
from shop.cart import Cart
from shop.models import Item

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Money(unittest.TestCase):
    def test_format_cents(self):
        from shop.money import format_cents
        self.assertEqual(format_cents(1234), "$12.34")
        self.assertEqual(format_cents(5), "$0.05")
        self.assertEqual(format_cents(0), "$0.00")

    def test_no_duplicate_money_formatting(self):
        for name in ("cart.py", "report.py"):
            src = (ROOT / "shop" / name).read_text()
            self.assertNotRegex(src, r"/\s*100", f"{name} still formats money itself")
            self.assertIn("format_cents", src, f"{name} does not use format_cents")


class Coupons(unittest.TestCase):
    def cart(self, n, price):
        c = Cart(); c.add(Item("x", "X", price), n); return c

    def test_save10(self):
        c = self.cart(2, 1000); c.apply_coupon("SAVE10")
        self.assertEqual(c.total_cents(), 1800)

    def test_bulk_applies_at_ten_items(self):
        c = self.cart(10, 100); c.apply_coupon("BULK")
        self.assertEqual(c.total_cents(), 500)

    def test_bulk_not_below_ten_items(self):
        c = self.cart(9, 100); c.apply_coupon("BULK")
        self.assertEqual(c.total_cents(), 900)

    def test_unknown_coupon(self):
        with self.assertRaises(ValueError):
            self.cart(1, 100).apply_coupon("NOPE")
