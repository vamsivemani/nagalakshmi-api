from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from utils.config import load_settings
from utils.db import build_engine
from utils.security import make_auth_dependencies

from .repositories.postgres import PostgresOrderRepository
from .schemas import AddItemsRequest, CreateOrderRequest, Order, OrderItem, OrderItemInput, PagedOrders, UpdateStatusRequest

settings = load_settings()
engine = build_engine(settings)
require_authenticated, require_admin = make_auth_dependencies(settings)

app = FastAPI(title="Nagalakshmi Order Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

repo = PostgresOrderRepository(engine)


def _assert_can_view_order(order_customer_id: str, user: dict) -> None:
    if user.get("role") == "customer" and user.get("sub") != order_customer_id:
        raise HTTPException(status_code=403, detail="You can only view your own orders.")


@app.get("/customers/{customer_id}/orders", response_model=PagedOrders)
def list_orders(
    customer_id: str,
    query: Optional[str] = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(4, ge=1, le=100),
    user: dict = Depends(require_authenticated),
):
    if user.get("role") == "customer" and user.get("sub") != customer_id:
        raise HTTPException(status_code=403, detail="You can only view your own orders.")

    if user.get("role") == "customer":
        active = repo.is_customer_active(customer_id)
        if active is None:
            raise HTTPException(status_code=404, detail="Customer not found.")
        if not active:
            # 401, not 403: the frontend's http client treats 401 as "force logout",
            # which is exactly what an offboarded customer's live session needs.
            raise HTTPException(status_code=401, detail="Your access has been revoked. Contact your administrator.")

    items, total = repo.list_for_customer(customer_id, query, page, pageSize)
    return PagedOrders(items=[Order(**i) for i in items], total=total)


@app.post("/customers/{customer_id}/orders", response_model=Order, status_code=201)
def create_order(customer_id: str, body: CreateOrderRequest, _admin: dict = Depends(require_admin)):
    if not repo.is_valid_status(body.status):
        raise HTTPException(status_code=400, detail=f'"{body.status}" is not a valid order status.')

    items = [item.model_dump() for item in body.items]
    order = repo.create_order(customer_id, body.status, items)
    return Order(**order)


@app.delete("/orders/{order_id}", status_code=204)
def delete_order(order_id: str, _admin: dict = Depends(require_admin)):
    if not repo.delete_order(order_id):
        raise HTTPException(status_code=404, detail="Order not found.")


@app.get("/order-statuses", response_model=List[str])
def order_statuses(_user: dict = Depends(require_authenticated)):
    return repo.get_status_options()


@app.patch("/orders/{order_id}/status", response_model=Order)
def update_order_status(order_id: str, body: UpdateStatusRequest, _admin: dict = Depends(require_admin)):
    if not repo.is_valid_status(body.status):
        raise HTTPException(status_code=400, detail=f'"{body.status}" is not a valid order status.')

    order = repo.update_status(order_id, body.status)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return Order(**order)


@app.get("/orders/{order_id}/items", response_model=List[OrderItem])
def list_order_items(order_id: str, user: dict = Depends(require_authenticated)):
    order = repo.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    _assert_can_view_order(order["customer_id"], user)
    return [OrderItem(**i) for i in repo.list_items(order_id)]


@app.post("/orders/{order_id}/items", response_model=List[OrderItem], status_code=201)
def add_order_items(order_id: str, body: AddItemsRequest, _admin: dict = Depends(require_admin)):
    if not repo.get_order(order_id):
        raise HTTPException(status_code=404, detail="Order not found.")

    items = [item.model_dump() for item in body.items]
    return [OrderItem(**i) for i in repo.add_items(order_id, items)]


@app.put("/orders/{order_id}/items/{line_item_id}", response_model=OrderItem)
def update_order_item(order_id: str, line_item_id: int, body: OrderItemInput, _admin: dict = Depends(require_admin)):
    item = repo.update_item(order_id, line_item_id, body.model_dump())
    if not item:
        raise HTTPException(status_code=404, detail="Line item not found on this order.")
    return OrderItem(**item)


@app.delete("/orders/{order_id}/items/{line_item_id}", status_code=204)
def delete_order_item(order_id: str, line_item_id: int, _admin: dict = Depends(require_admin)):
    if not repo.delete_item(order_id, line_item_id):
        raise HTTPException(status_code=404, detail="Line item not found on this order.")


# lifespan="off": no startup/shutdown events to run, skip the ASGI lifespan
# protocol entirely. api_gateway_base_path: only set if API Gateway sends a
# stage prefix (e.g. a REST API without a custom domain) — see utils/config.py.
handler = Mangum(app, lifespan="off", api_gateway_base_path=settings.api_gateway_base_path)
