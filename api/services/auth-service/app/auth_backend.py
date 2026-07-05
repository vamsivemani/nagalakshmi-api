from abc import ABC, abstractmethod

from .repositories.base import CredentialStore
from .schemas import UserProfile

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin"
CUSTOMER_PASSWORD = "default"


class AuthError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


class AuthBackend(ABC):
    @abstractmethod
    def authenticate(self, username: str, password: str) -> UserProfile:
        """Raises AuthError on failure."""


class LocalAuthBackend(AuthBackend):
    """Interim scheme: admin is one hardcoded credential, customers all share
    one password and are looked up by customer_id in the DB. Swap for a
    CognitoAuthBackend later — main.py's route doesn't need to change, only
    which AuthBackend gets constructed."""

    def __init__(self, credential_store: CredentialStore):
        self._credential_store = credential_store

    def authenticate(self, username: str, password: str) -> UserProfile:
        username = username.strip()

        if username.lower() == ADMIN_USERNAME:
            if password != ADMIN_PASSWORD:
                raise AuthError(401, "Invalid username or password.")
            return UserProfile(id="admin", name="Admin", email="admin@erp.internal", role="admin")

        if password != CUSTOMER_PASSWORD:
            raise AuthError(401, "Invalid username or password.")

        customer = self._credential_store.find_customer(username)
        if not customer:
            raise AuthError(401, "Invalid username or password.")
        if not customer["is_active"]:
            raise AuthError(401, "Your access has been revoked. Contact your administrator.")

        return UserProfile(id=customer["id"], name=customer["name"], email=customer["email"], role="customer")


class CognitoAuthBackend(AuthBackend):
    """Placeholder — not wired up yet. Once Cognito is configured, implement
    authenticate() to call Cognito's InitiateAuth (or admin-initiate-auth)
    with the pool/client ID, map the returned tokens/claims to a UserProfile,
    and raise AuthError on failure the same way LocalAuthBackend does. Then
    swap the one line in main.py that constructs `auth_backend` — nothing
    else (routes, schemas, the rest of the services) needs to change."""

    def authenticate(self, username: str, password: str) -> UserProfile:
        raise NotImplementedError("Cognito authentication is not configured yet — using LocalAuthBackend for now.")
