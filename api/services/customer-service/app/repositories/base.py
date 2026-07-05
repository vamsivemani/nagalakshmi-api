from abc import ABC, abstractmethod
from typing import List, Optional, Tuple, TypedDict


class CustomerRecord(TypedDict):
    id: str
    name: str
    email: str
    active: bool


class CustomerInUseError(Exception):
    """Raised on delete when FK constraints (existing orders) block it."""


class CustomerRepository(ABC):
    """Swap the Postgres implementation for a different backing store later
    (e.g. DynamoDB) without touching main.py's route logic."""

    @abstractmethod
    def list(self, query: Optional[str], page: int, page_size: int) -> Tuple[List[CustomerRecord], int]: ...

    @abstractmethod
    def get(self, customer_id: str) -> Optional[CustomerRecord]: ...

    @abstractmethod
    def create(
        self, customer_id: str, first_name: str, last_name: str, email: str, contact_number: Optional[str]
    ) -> CustomerRecord: ...

    @abstractmethod
    def update(
        self, customer_id: str, first_name: str, last_name: str, email: str, contact_number: Optional[str]
    ) -> Optional[CustomerRecord]: ...

    @abstractmethod
    def delete(self, customer_id: str) -> bool:
        """Raises CustomerInUseError if the customer has existing orders."""

    @abstractmethod
    def set_active(self, customer_id: str, active: bool) -> Optional[CustomerRecord]: ...


class AccessProvider(ABC):
    """Extension point for enabling/disabling login access in an external
    identity provider (Cognito, later). See NoopAccessProvider — does nothing
    today, but the onboard/offboard/create routes already call it, so wiring
    up Cognito later means implementing this interface, not changing routes."""

    @abstractmethod
    def enable(self, customer_id: str) -> None: ...

    @abstractmethod
    def disable(self, customer_id: str) -> None: ...
