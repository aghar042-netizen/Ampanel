import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from providers.base import BasePanelProvider, PanelProviderError, get_provider, normalize_ptype
from providers.pasarguard import PasarguardProvider


class ProviderContractTests(unittest.TestCase):
    def test_normalize_supported_provider_types(self):
        self.assertEqual(normalize_ptype("xui"), "xui")
        self.assertEqual(normalize_ptype("pasarguard"), "pasarguard")
        self.assertEqual(normalize_ptype(""), "xui")

    def test_unknown_provider_fails_closed(self):
        with self.assertRaises(PanelProviderError):
            normalize_ptype("unknown")

    def test_factory_constructs_pasarguard_provider(self):
        provider = get_provider({"id": 1, "ptype": "pasarguard", "url": "https://panel.invalid"})
        self.assertIsInstance(provider, PasarguardProvider)

    def test_base_provider_methods_are_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            BasePanelProvider({"id": 1}).test_connection()


if __name__ == "__main__":
    unittest.main()
