from abc import ABC, abstractmethod
from typing import List, Optional, Tuple, TypedDict


class OrderRecord(TypedDict):
    id: str
    date: str
    details: str
    status: str
    customer_id: str


class OrderItemRecord(TypedDict):
    line_item_id: int
    item_name: str
    description: Optional[str]
    unit: Optional[str]
    quantity: int


class OrderItemInput(TypedDict):
    item_name: str
    description: Optional[str]
    unit: Optional[str]
    quantity: int


class OrderRepository(ABC):
    """Swap the Postgres implementation for a different backing store later
    without touching main.py's route logic."""

    @abstractmethod
    def list_for_customer(
        self, customer_id: str, query: Optional[str], page: int, page_size: int
    ) -> Tuple[List[OrderRecord], int]: ...

    @abstractmethod
    def get_order(self, order_id: str) -> Optional[OrderRecord]: ...

    @abstractmethod
    def create_order(self, customer_id: str, status: str, items: List[OrderItemInput]) -> OrderRecord:
        """Inserts the order and all its items in one transaction — if any
        item insert fails, the order insert rolls back too."""

    @abstractmethod
    def delete_order(self, order_id: str) -> bool:
        """order_details rows cascade at the DB level (ON DELETE CASCADE)."""

    @abstractmethod
    def get_status_options(self) -> List[str]: ...

    @abstractmethod
    def is_valid_status(self, status: str) -> bool: ...

    @abstractmethod
    def update_status(self, order_id: str, status: str) -> Optional[OrderRecord]: ...

    @abstractmethod
    def is_customer_active(self, customer_id: str) -> Optional[bool]:
        """None if the customer doesn't exist."""

    @abstractmethod
    def list_items(self, order_id: str) -> List[OrderItemRecord]: ...

    @abstractmethod
    def add_items(self, order_id: str, items: List[OrderItemInput]) -> List[OrderItemRecord]:
        """Inserts all items in one transaction — one failure rolls back the whole batch."""

    @abstractmethod
    def update_item(self, order_id: str, line_item_id: int, item: OrderItemInput) -> Optional[OrderItemRecord]: ...

    @abstractmethod
    def delete_item(self, order_id: str, line_item_id: int) -> bool: ...
