import unittest
from salebot import SaleBot


class ProductValidationTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.bot = SaleBot(lambda k: self.state.get(k, ""), lambda d: self.state.update(d),
                           lambda x: x, lambda x: x, lambda *a, **k: (200, {}),
                           lambda *a, **k: (200, {}), None, public_url=lambda: "https://example.test")

    def test_rejects_non_finite_volume_without_crashing(self):
        err = self.bot.save_plans([{"pid": "p1", "gb": "nan", "days": 30, "price": 1000}])
        self.assertIn("نامعتبر", err)
        self.assertEqual(self.bot.plan_list(), [])

    def test_rejects_duplicate_product_ids_atomically(self):
        err = self.bot.save_plans([
            {"pid": "same", "gb": 10, "days": 30, "price": 1000},
            {"pid": "same", "gb": 20, "days": 30, "price": 2000},
        ])
        self.assertIn("تکراری", err)
        self.assertEqual(self.bot.plan_list(), [])

    def test_preserves_zero_day_and_zero_gb_special_plans(self):
        err = self.bot.save_plans([{"pid": "unlimited", "gb": 0, "days": 0, "price": 0}])
        self.assertIsNone(err)
        self.assertEqual(self.bot.plan_list()[0]["gb"], 0)
        self.assertEqual(self.bot.plan_list()[0]["days"], 0)

    def test_rejects_more_than_twenty_products(self):
        err = self.bot.save_plans([{"pid": f"p{i}", "gb": 1, "days": 1, "price": 1} for i in range(21)])
        self.assertIn("۲۰", err)
        self.assertEqual(self.bot.plan_list(), [])


if __name__ == "__main__":
    unittest.main()
