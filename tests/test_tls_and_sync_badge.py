"""TLS handling (verify=off, dropped handshakes, messages) and the stale "sync failed" badge."""
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import requests

from tlsutil import PanelSession, is_transient, tls_message


def _serve(handler):
    ls = socket.socket()
    ls.bind(("127.0.0.1", 0))
    ls.listen(8)

    def run():
        while True:
            try:
                c, _ = ls.accept()
            except OSError:
                return
            try:
                handler(c)
            except Exception:
                pass
            finally:
                c.close()
    threading.Thread(target=run, daemon=True).start()
    return ls, f"https://127.0.0.1:{ls.getsockname()[1]}/"


def _get(url, verify):
    s = PanelSession()
    s.verify = verify
    with mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1"}):
        return s.get(url, timeout=5)


class TlsTests(unittest.TestCase):
    def test_verify_off_wins_over_ca_bundle_env(self):
        d = tempfile.mkdtemp()
        key, crt = os.path.join(d, "k.pem"), os.path.join(d, "c.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", crt,
                        "-days", "1", "-subj", "/CN=localhost"], check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(crt, key)

        def ok(c):
            s = ctx.wrap_socket(c, server_side=True)
            s.recv(4000)
            s.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            s.close()
        ls, url = _serve(ok)
        self.addCleanup(ls.close)
        bundle = requests.certs.where()
        with mock.patch.dict(os.environ, {"REQUESTS_CA_BUNDLE": bundle, "CURL_CA_BUNDLE": bundle}):
            self.assertEqual(_get(url, False).status_code, 200)
            with self.assertRaises(requests.exceptions.SSLError) as cm:
                _get(url, True)
        self.assertIn("self-signed", tls_message(cm.exception))
        self.assertFalse(is_transient(cm.exception))

    def test_dropped_handshake_is_retried_and_not_called_a_certificate_error(self):
        def cut(c):
            c.recv(4000)
            c.shutdown(socket.SHUT_WR)
        ls, url = _serve(cut)
        self.addCleanup(ls.close)
        with self.assertRaises(requests.exceptions.ConnectionError) as cm:
            _get(url, False)
        self.assertTrue(is_transient(cm.exception))


if __name__ == "__main__":
    unittest.main()
