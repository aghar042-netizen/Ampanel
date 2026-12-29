"""Panel (node) reachability alerts: one Telegram message on down, one on recovery, no repeats."""
import json, os, socket, sys, tempfile, unittest
from contextlib import contextmanager
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class FakeConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, *a):
        return self

    def fetchall(self):
        return self.rows


class Harness(unittest.TestCase):
    def setUp(self):
        self.panels = [{"id": 1, "name": "DE", "url": "https://de.example.com:2053"},
                       {"id": 2, "name": "NL", "url": "https://nl.example.com"}]
        self.up = {"1": True, "2": True}          # reachability per panel id, set by each test
        self.settings = {"node_health_state": "{}", "telegram_failed_checks": "1"}
        self.sent = []
        self.saved = []
        xp._TG_MON_STATE["nodes"] = {}
        xp._TG_MON_STATE.pop("nodes_loaded", None)

        @contextmanager
        def fake_db():
            yield FakeConn([dict(p) for p in self.panels])

        def probe(url):                            # same contract as the real _node_probe
            if not url:
                return None
            return self.up[str(next(p["id"] for p in self.panels if p["url"] == url))]

        patches = [
            mock.patch.object(xp, "db", fake_db),
            mock.patch.object(xp, "_node_probe", side_effect=probe),
            mock.patch.object(xp, "_setting_get", side_effect=lambda k, d="": self.settings.get(k, d)),
            mock.patch.object(xp, "_setting_set", side_effect=lambda v: (self.saved.append(v), self.settings.update(v))),
            mock.patch.object(xp, "_telegram_notify_event", side_effect=lambda ev, msg: self.sent.append((ev, msg))),
        ]
        for p in patches:
            p.start(); self.addCleanup(p.stop)

    def restart(self):
        """Simulate an AMPanel restart: in-memory state gone, settings kept."""
        xp._TG_MON_STATE["nodes"] = {}
        xp._TG_MON_STATE.pop("nodes_loaded", None)


class Transitions(Harness):
    def test_down_once_then_recovery_once(self):
        self.up["1"] = False
        xp._node_health_tick()
        self.assertEqual([e for e, _ in self.sent], ["nodes_down"])
        self.assertIn("DE", self.sent[0][1])
        self.sent.clear()
        for _ in range(3):                         # still down: no repeats
            xp._node_health_tick()
        self.assertEqual(self.sent, [])
        self.up["1"] = True
        xp._node_health_tick()
        self.assertEqual([e for e, _ in self.sent], ["nodes_up"])
        self.sent.clear()
        xp._node_health_tick()                     # stays up: nothing
        self.assertEqual(self.sent, [])

    def test_failed_checks_threshold(self):
        self.settings["telegram_failed_checks"] = "2"
        self.up["1"] = False
        xp._node_health_tick()
        self.assertEqual(self.sent, [])            # first miss is tolerated
        xp._node_health_tick()
        self.assertEqual([e for e, _ in self.sent], ["nodes_down"])

    def test_blip_does_not_send_recovery(self):
        self.settings["telegram_failed_checks"] = "2"
        self.up["1"] = False
        xp._node_health_tick()
        self.up["1"] = True
        xp._node_health_tick()
        self.assertEqual(self.sent, [])

    def test_each_panel_is_independent(self):
        self.up["2"] = False
        xp._node_health_tick()
        self.assertEqual([m for _, m in self.sent], ["Node is unreachable: NL"])

    def test_no_url_is_skipped(self):
        self.panels[0]["url"] = ""
        self.up["1"] = False
        xp._node_health_tick()
        self.assertEqual(self.sent, [])


class Persistence(Harness):
    def test_restart_while_still_down_does_not_announce_again(self):
        self.up["1"] = False
        xp._node_health_tick()
        self.assertEqual([e for e, _ in self.sent], ["nodes_down"])
        self.sent.clear()
        self.restart()
        xp._node_health_tick()
        self.assertEqual(self.sent, [])

    def test_restart_then_recovery_is_announced(self):
        self.up["1"] = False
        xp._node_health_tick()
        self.sent.clear()
        self.restart()
        self.up["1"] = True
        xp._node_health_tick()
        self.assertEqual([e for e, _ in self.sent], ["nodes_up"])

    def test_state_saved_only_on_change(self):
        xp._node_health_tick()                     # everything up, nothing changed
        self.assertEqual(self.saved, [])
        self.up["1"] = False
        xp._node_health_tick()
        self.assertEqual(len(self.saved), 1)
        saved = json.loads(self.settings["node_health_state"])
        self.assertTrue(saved["1"]["down"])
        self.assertFalse(saved["2"]["down"])

    def test_deleted_panel_is_forgotten(self):
        self.up["2"] = False
        xp._node_health_tick()
        self.panels.pop()                          # NL removed from AMPanel
        xp._node_health_tick()
        self.assertNotIn("2", xp._TG_MON_STATE["nodes"])


class Probe(unittest.TestCase):
    def test_open_port_is_up_and_closed_port_is_down(self):
        srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
        port = srv.getsockname()[1]
        try:
            self.assertTrue(xp._node_probe(f"http://127.0.0.1:{port}"))
        finally:
            srv.close()
        self.assertFalse(xp._node_probe(f"http://127.0.0.1:{port}"))   # listener closed now

    def test_no_host_returns_none(self):
        self.assertIsNone(xp._node_probe(""))
        self.assertIsNone(xp._node_probe("not a url"))

    def test_interval_is_three_minutes(self):
        self.assertEqual(xp.NODE_CHECK_INTERVAL, 180)


if __name__ == "__main__":
    unittest.main()
