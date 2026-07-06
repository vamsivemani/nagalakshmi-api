from typing import List, Optional

from pydantic import BaseModel


class Customer(BaseModel):
    id: str
    name: str
    email: str
    active: bool


class PagedCustomers(BaseModel):
    items: List[Customer]
    total: int


class CreateCustomerRequest(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    contact_number: Optional[str] = None


class UpdateCustomerRequest(BaseModel):
    first_name: str
    last_name: str
    email: str
    contact_number: Optional[str] = None


class SetActiveRequest(BaseModel):
    active: bool
