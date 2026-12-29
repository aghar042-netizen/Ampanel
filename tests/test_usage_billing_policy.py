import unittest
import usage_billing

class FixedRateBillingTests(unittest.TestCase):
    def test_multiplier_rows_are_ignored(self):
        class Conn:
            def execute(self, *_args):
                raise AssertionError("legacy multiplier table must not be queried")
        result = usage_billing.resolve_billing(Conn(), 1, [10, 11], "[10,11]", 10, [10,11])
        self.assertTrue(result.ok)
        self.assertEqual(usage_billing.GB, 1024**3)

    def test_empty_inbound_still_uses_measured_rate(self):
        class Conn:
            def execute(self, *_args):
                raise AssertionError("legacy multiplier table must not be queried")
        result = usage_billing.resolve_billing(Conn(), 1, [], None, None, [])
        self.assertTrue(result.ok)

if __name__ == "__main__":
    unittest.main()
