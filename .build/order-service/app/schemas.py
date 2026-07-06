from typing import List, Optional

from pydantic import BaseModel, Field


class Order(BaseModel):
    id: str
    date: str
    details: str
    status: str
    customer_id: str


class PagedOrders(BaseModel):
    items: List[Order]
    total: int


class UpdateStatusRequest(BaseModel):
    status: str


class OrderItem(BaseModel):
    line_item_id: int
    item_name: str
    description: Optional[str] = None
    unit: Optional[str] = None
    quantity: int


class OrderItemInput(BaseModel):
    item_name: str
    description: Optional[str] = None
    unit: Optional[str] = None
    quantity: int = Field(gt=0)


class CreateOrderRequest(BaseModel):
    status: str
    items: List[OrderItemInput] = Field(default_factory=list)


class AddItemsRequest(BaseModel):
    items: List[OrderItemInput]
