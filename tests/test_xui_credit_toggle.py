"""Ensure the 3x-ui provider's credit toggle maps to the native client enable flag."""
import unittest
from unittest.mock import Mock

from providers.xui_provider import XUIProvider


class XUICreditToggleTests(unittest.TestCase):
    def test_disable_and_enable_delegate_to_xui_update_client(self):
        backend = Mock()
        backend.fns = {"update_client": Mock()}
        panel = {"id": 17}
        provider = XUIProvider(panel, backend)

        provider.set_enabled("credit-user", "remote-1", enabled=False)
        provider.set_enabled("credit-user", "remote-1", enabled=True)

        update_client = backend.fns["update_client"]
        self.assertEqual(update_client.call_count, 2)
        calls = update_client.call_args_list
        self.assertEqual(calls[0].args[0], panel)
        self.assertEqual(calls[0].args[1], "credit-user")
        self.assertIs(calls[0].kwargs["enabled"], False)
        self.assertIs(calls[1].kwargs["enabled"], True)


if __name__ == "__main__":
    unittest.main()
