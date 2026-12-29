"""Provider factory registry. Registration is explicit; unknown types fail closed."""
from .base import ProviderError


class ProviderRegistry:
    def __init__(self):
        self._providers = {}

    def register(self, provider_type, provider_class):
        key = str(provider_type or "").strip().lower()
        if not key or not isinstance(provider_class, type):
            raise ValueError("provider_type and provider class are required")
        self._providers[key] = provider_class

    def create(self, provider_type, panel, credentials=None, settings=None):
        key = str(provider_type or "").strip().lower()
        cls = self._providers.get(key)
        if cls is None:
            raise ProviderError(f"Unsupported panel provider: {key or 'empty'}", code="unsupported_provider")
        return cls(panel, credentials=credentials, settings=settings)

    def supported_types(self):
        return tuple(sorted(self._providers))


registry = ProviderRegistry()
