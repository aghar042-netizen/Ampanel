"""Regression tests for the shared AMPanel coefficient quota formula."""
import os
import tempfile
import unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123",
                  SECRET_KEY="k" * 48, DB_PATH=os.path.join(_TMP.name, "panel.db"))
import app


class CoefficientMathTests(unittest.TestCase):
    def test_base_volume_is_divided_by_coefficient(self):
        gb = app.GB
        self.assertEqual(app._effective_quota_bytes(10, 2), 5 * gb)
        self.assertEqual(app._effective_quota_bytes(20, 2), 10 * gb)
        self.assertEqual(app._effective_quota_bytes(30, 1.5), 20 * gb)

    def test_unlimited_quota_remains_zero(self):
        self.assertEqual(app._effective_quota_bytes(0, 2), 0)

    def test_invalid_coefficient_is_rejected(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                app._effective_quota_bytes(10, value)


if __name__ == "__main__":
    unittest.main()
