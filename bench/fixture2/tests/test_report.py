import unittest
from shop.cart import Cart
from shop.models import Item
from shop.report import receipt


class ReportTest(unittest.TestCase):
    def test_receipt_total(self):
        c = Cart()
        c.add(Item("b1", "Book", 1000), 2)
        c.set_discount(10)
        self.assertIn("TOTAL  $18.00", receipt(c))
