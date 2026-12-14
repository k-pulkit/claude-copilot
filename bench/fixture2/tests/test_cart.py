import unittest
from shop.cart import Cart
from shop.models import Item

PEN = Item("p1", "Pen", 250)
BOOK = Item("b1", "Book", 1000)


class CartTest(unittest.TestCase):
    def test_add_same_item_twice_adds_quantities(self):
        c = Cart()
        c.add(PEN, 1)
        c.add(PEN, 2)
        self.assertEqual(c.item_count(), 3)

    def test_ten_percent_discount(self):
        c = Cart()
        c.add(BOOK, 2)
        c.set_discount(10)
        self.assertEqual(c.total_cents(), 1800)

    def test_summary(self):
        c = Cart()
        c.add(PEN, 2)
        self.assertEqual(c.summary(), "2 items, total $5.00")
