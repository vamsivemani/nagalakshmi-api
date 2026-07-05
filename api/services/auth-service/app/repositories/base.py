from abc import ABC, abstractmethod
from typing import Optional, TypedDict


class CustomerRecord(TypedDict):
    id: str
    name: str
    email: str
    is_active: bool


class CredentialStore(ABC):
    """Looks up customer accounts for login/session checks. Swap the Postgres
    implementation for a Cognito-backed one later without touching auth_backend.py."""

    @abstractmethod
    def find_customer(self, customer_id: str) -> Optional[CustomerRecord]: ...
