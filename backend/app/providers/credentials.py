import keyring
from keyring.errors import KeyringError

SERVICE_NAME = "agentic-ai-coder"


def mask_api_key(key: str | None) -> str | None:
    """Return a masked representation of an API key, never exposing the full secret."""
    if not key:
        return None
    if len(key) <= 6:
        return "***"
    return f"{key[:3]}***{key[-4:]}"


class CredentialStore:
    """OS credential store wrapper using Python keyring."""

    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self.service_name = service_name
        self._memory_fallback: dict[str, str] = {}

    def set_key(self, provider: str, api_key: str) -> None:
        try:
            keyring.set_password(self.service_name, provider, api_key)
        except KeyringError:
            self._memory_fallback[provider] = api_key

    def get_key(self, provider: str) -> str | None:
        try:
            val = keyring.get_password(self.service_name, provider)
            if val is not None:
                return val
        except KeyringError:
            pass
        return self._memory_fallback.get(provider)

    def delete_key(self, provider: str) -> None:
        self._memory_fallback.pop(provider, None)
        try:
            keyring.delete_password(self.service_name, provider)
        except KeyringError:
            pass


credential_store = CredentialStore()
