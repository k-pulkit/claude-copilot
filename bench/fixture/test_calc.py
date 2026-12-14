import unittest
from calc import average, safe_divide


class CalcTest(unittest.TestCase):
    def test_average(self):
        self.assertEqual(average([2, 4, 6]), 4)

    def test_divide(self):
        self.assertEqual(safe_divide(9, 3), 3)


if __name__ == "__main__":
    unittest.main()
