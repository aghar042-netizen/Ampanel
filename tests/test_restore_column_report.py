"""A restore must not silently lose data: backup columns the table does not define are reported."""
import os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ.setdefault("DB_PATH", os.path.join(_TMP.name, "column-report.db"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402


class ColumnReportTests(unittest.TestCase):
    def test_unknown_columns_are_reported_and_known_values_kept(self):
        rows = [{"id": 9, "ts": 1700000000, "actor": "o", "action": "x", "target": "t", "detail": "d",
                 "legacy_extra": "lost?"}]
        report = {}
        with xp.app.test_request_context():
            xp._xp_apply({"sa_audit": rows}, report=report)
        self.assertEqual(report.get("dropped_columns"), {"sa_audit": ["legacy_extra"]})
        with xp.db() as c:
            got = [tuple(r) for r in c.execute("SELECT id, actor, action FROM sa_audit WHERE id=9")]
        self.assertEqual(got, [(9, "o", "x")])

    def test_no_report_when_columns_match(self):
        report = {}
        with xp.app.test_request_context():
            xp._xp_apply({"sa_audit": [{"id": 10, "ts": 1, "actor": "a", "action": "b", "target": "c", "detail": ""}]},
                         report=report)
        self.assertNotIn("dropped_columns", report)


if __name__ == "__main__":
    unittest.main()
