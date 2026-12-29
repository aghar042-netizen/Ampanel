import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import netguard


def fake_resolver(mapping):
    def gai(host, port, type=0, **kw):
        return [(2, 1, 6, "", (mapping[host], port))]
    return gai


class NetguardTests(unittest.TestCase):
    def test_always_blocked(self):
        for u in ("http://169.254.169.254/latest/meta-data", "http://[fe80::1]/", "http://metadata.google.internal/",
                  "http://0.0.0.0:2053", "http://[::ffff:169.254.169.254]/", "http://224.0.0.1/"):
            self.assertIsNotNone(netguard.check_url(u), u)

    def test_bad_scheme_creds_and_format(self):
        for u in ("file:///etc/passwd", "ftp://example.com", "gopher://x", "http://user:pw@10.0.0.1/", "http://", "", "http://10.0.0.1:99999/"):
            self.assertIsNotNone(netguard.check_url(u, resolve=False), u)

    def test_private_allowed_for_panels_but_not_public_policy(self):
        for u in ("https://10.1.2.3:2053", "http://127.0.0.1:2053", "http://192.168.1.5"):
            self.assertIsNone(netguard.check_url(u), u)
            self.assertIsNotNone(netguard.check_url(u, allow_private=False), u)

    def test_hostname_resolving_to_blocked_ip(self):
        with mock.patch("socket.getaddrinfo", fake_resolver({"evil.example": "169.254.169.254"})):
            self.assertIsNotNone(netguard.check_url("https://evil.example/"))
        with mock.patch("socket.getaddrinfo", fake_resolver({"intranet.example": "10.0.0.8"})):
            self.assertIsNone(netguard.check_url("https://intranet.example/"))
            self.assertIsNotNone(netguard.check_url("https://intranet.example/", allow_private=False))

    def test_obfuscated_ip_spellings_are_checked_after_resolution(self):
        # getaddrinfo normalises decimal/hex forms; the guard checks what they resolve to
        with mock.patch("socket.getaddrinfo", fake_resolver({"2130706433": "127.0.0.1", "0x7f.1": "127.0.0.1"})):
            self.assertIsNotNone(netguard.check_url("http://2130706433/", allow_private=False))
            self.assertIsNotNone(netguard.check_url("http://0x7f.1/", allow_private=False))

    def test_public_host_ok(self):
        with mock.patch("socket.getaddrinfo", fake_resolver({"panel.example.com": "93.184.216.34"})):
            self.assertIsNone(netguard.check_url("https://panel.example.com/", allow_private=False))

    def test_unresolvable(self):
        import socket
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror):
            self.assertEqual(netguard.check_url("https://nope.invalid/"), "hostname could not be resolved")


if __name__ == "__main__":
    unittest.main()
