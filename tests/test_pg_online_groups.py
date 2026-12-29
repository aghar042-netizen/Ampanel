import time
import unittest
from datetime import datetime, timezone, timedelta

import app as appmod


class PgOnlineTests(unittest.TestCase):
    def iso(self, secs_ago):
        return (datetime.now(timezone.utc) - timedelta(seconds=secs_ago)).isoformat()

    def test_recent_online_at_is_online(self):
        users = [dict(username="a", online_at=self.iso(10)),
                 dict(username="b", online_at=self.iso(3600)),
                 dict(username="c", online_at=""),
                 dict(username="d", online_at=None)]
        self.assertEqual(appmod._pg_online_names(users), {"a"})

    def test_z_suffix_and_naive(self):
        z = (datetime.now(timezone.utc) - timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        naive = (datetime.now(timezone.utc) - timedelta(seconds=5)).replace(tzinfo=None).isoformat()
        self.assertEqual(appmod._pg_online_names([dict(username="x", online_at=z), dict(username="y", online_at=naive)]), {"x", "y"})

    def test_split_and_fold(self):
        pg = appmod._split_res("pasarguard", ["g1", "g2"])
        xu = appmod._split_res("xui", ["i1"])
        self.assertEqual((pg["group_count"], pg["xui_inbound_count"]), (2, 0))
        self.assertEqual((xu["group_count"], xu["xui_inbound_count"]), (0, 1))
        rows = [dict(email="u", external=False, panel="A", used=1, real=1, inbound_count=1, inbound_names=["i1"], online=False, **xu),
                dict(email="U", external=True, panel="B", used=2, real=2, inbound_count=2, inbound_names=["g1", "g2"], online=True, **pg)]
        out = appmod._fold_same_name(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["group_count"], out[0]["xui_inbound_count"], out[0]["inbound_count"]), (2, 1, 3))
        self.assertEqual(out[0]["inbound_names"], ["i1", "g1", "g2"])
        self.assertTrue(out[0]["online"])


if __name__ == "__main__":
    unittest.main()
