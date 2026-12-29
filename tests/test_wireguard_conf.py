"""WireGuard .conf / QR for 3x-ui native WireGuard clients (wireguard_conf.py + client_sub)."""
import base64, json, os, sys, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wireguard_conf as wg  # noqa: E402
import app as xp  # noqa: E402

# RFC 7748 section 6.1 (Alice): private key -> public key
ALICE_PRIV = "dwdtCnMYpX08FsFyUbJmRd9ML4frwJkqsXf7pR25LCo="
ALICE_PUB = "hSDwCYkwp1R0i33ctD73Wg2/Og0mOBr066SpjqqbTmo="
CLIENT_PRIV = base64.b64encode(bytes(range(1, 33))).decode()
PSK = base64.b64encode(bytes(range(40, 72))).decode()


def inbound(**over):
    settings = {"secretKey": ALICE_PRIV, "dns": "10.10.0.1", "mtu": 1380,
                "clients": [{"email": "john", "privateKey": CLIENT_PRIV, "allowedIPs": ["10.0.0.7/32"],
                             "preSharedKey": PSK, "keepAlive": 25, "enable": True}]}
    ib = {"id": 3, "remark": "WG-DE", "protocol": "wireguard", "port": 51820, "enable": True,
          "settings": json.dumps(settings)}
    ib.update(over)
    return ib


class ServerKey(unittest.TestCase):
    def test_public_key_matches_rfc7748_vector(self):
        self.assertEqual(wg.server_public_key(ALICE_PRIV), ALICE_PUB)

    def test_bad_key_gives_empty(self):
        self.assertEqual(wg.server_public_key("not-a-key"), "")
        self.assertEqual(wg.server_public_key(""), "")


class BuildConf(unittest.TestCase):
    def test_full_config(self):
        ib = inbound()
        conf = wg.build_conf(ib, wg.clients_of(ib)[0], "vpn.example.com", 51820)
        self.assertEqual(conf, (
            "[Interface]\n"
            f"PrivateKey = {CLIENT_PRIV}\n"
            "Address = 10.0.0.7/32\n"
            "DNS = 10.10.0.1\n"
            "MTU = 1380\n"
            "\n# WG-DE - john\n"
            "\n[Peer]\n"
            f"PublicKey = {ALICE_PUB}\n"
            f"PresharedKey = {PSK}\n"
            "AllowedIPs = 0.0.0.0/0, ::/0\n"
            "Endpoint = vpn.example.com:51820\n"
            "PersistentKeepalive = 25\n"))

    def test_defaults_when_optional_fields_missing(self):
        ib = inbound()
        s = json.loads(ib["settings"]); s.pop("dns"); s.pop("mtu")
        cl = dict(s["clients"][0]); cl.pop("preSharedKey"); cl.pop("keepAlive"); cl["allowedIPs"] = "10.0.0.9/32, fd00::9/128"
        s["clients"] = [cl]; ib["settings"] = s
        conf = wg.build_conf(ib, cl, "[2001:db8::1]", 51820)
        self.assertIn("DNS = 1.1.1.1, 1.0.0.1\n", conf)
        self.assertNotIn("MTU", conf)
        self.assertNotIn("PresharedKey", conf)
        self.assertNotIn("PersistentKeepalive", conf)
        self.assertIn("Address = 10.0.0.9/32\n", conf)           # first address only
        self.assertIn("Endpoint = [2001:db8::1]:51820\n", conf)

    def test_refuses_to_build_incomplete_clients(self):
        ib = inbound()
        base = wg.clients_of(ib)[0]
        for patch in ({"privateKey": ""}, {"privateKey": "short"}, {"allowedIPs": []}, {"preSharedKey": "bad"}):
            self.assertIsNone(wg.build_conf(ib, dict(base, **patch), "h", 1), patch)
        bad = inbound(); s = json.loads(bad["settings"]); s["secretKey"] = ""; bad["settings"] = s
        self.assertIsNone(wg.build_conf(bad, dict(base), "h", 1))
        self.assertIsNone(wg.build_conf(ib, dict(base), "", 1))
        self.assertIsNone(wg.build_conf(ib, dict(base), "h", 70000))


class Selection(unittest.TestCase):
    def test_clients_take_precedence_over_legacy_peers(self):
        ib = inbound(); s = json.loads(ib["settings"]); s["peers"] = [{"email": "old", "privateKey": CLIENT_PRIV}]
        ib["settings"] = s
        self.assertEqual([c["email"] for c in wg.clients_of(ib)], ["john"])

    def test_legacy_peers_used_when_no_clients(self):
        ib = inbound(); s = json.loads(ib["settings"]); s["clients"] = []; s["peers"] = [{"email": "old"}]
        ib["settings"] = s
        self.assertEqual([c["email"] for c in wg.clients_of(ib)], ["old"])

    def test_is_wireguard_and_enabled(self):
        self.assertTrue(wg.is_wireguard(inbound()))
        self.assertFalse(wg.is_wireguard(inbound(protocol="vless")))
        ib = inbound(); c = wg.clients_of(ib)[0]
        self.assertTrue(wg.client_enabled(ib, c))
        self.assertFalse(wg.client_enabled(inbound(enable=False), c))
        self.assertFalse(wg.client_enabled(ib, dict(c, enable=False)))


class ClientEndpoint(unittest.TestCase):
    def test_wireguard_block_in_client_sub(self):
        ibs = [inbound(), inbound(id=4, protocol="vless", settings="{}")]
        row = {"email": "john", "panel_id": 1, "admin_id": 0}
        panel = {"id": 1, "ptype": "xui", "name": "p", "host": "vpn.example.com", "url": "https://p.example.com"}
        with mock.patch.object(xp, "panel_row", return_value=panel), \
             mock.patch.object(xp, "inbounds", return_value=ibs):
            out = xp._wg_configs_for(row, "john")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["inbound_id"], 3)
        self.assertTrue(out[0]["conf"].startswith("[Interface]"))
        self.assertTrue(out[0]["qr"].startswith("data:image/svg+xml;base64,"))

    def test_disabled_client_gets_no_private_material(self):
        ibs = [inbound(enable=False)]
        panel = {"id": 1, "ptype": "xui", "name": "p", "host": "vpn.example.com"}
        with mock.patch.object(xp, "panel_row", return_value=panel), mock.patch.object(xp, "inbounds", return_value=ibs):
            out = xp._wg_configs_for({"panel_id": 1}, "john")
        self.assertEqual(out[0]["enabled"], False)
        self.assertIsNone(out[0]["conf"])
        self.assertIsNone(out[0]["qr"])

    def test_pasarguard_panel_is_skipped(self):
        with mock.patch.object(xp, "panel_row", return_value={"id": 1, "ptype": "pasarguard"}), \
             mock.patch.object(xp, "inbounds") as ib_list:
            self.assertEqual(xp._wg_configs_for({"panel_id": 1}, "john"), [])
            ib_list.assert_not_called()

    def test_qr_is_local_only(self):
        # No external QR service may receive a private key, even if qrcode is missing.
        with mock.patch.dict(sys.modules, {"qrcode": None}):
            self.assertIsNone(xp._wg_qr_svg("[Interface]\nPrivateKey = x\n"))


if __name__ == "__main__":
    unittest.main()
