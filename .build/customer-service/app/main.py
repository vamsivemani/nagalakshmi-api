from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from utils.config import load_settings
from utils.db import build_engine
from utils.security import make_auth_dependencies

from .repositories.base import AccessProvider, CustomerInUseError
from .repositories.postgres import NoopAccessProvider, PostgresCustomerRepository
from .schemas import Customer, CreateCustomerRequest, PagedCustomers, SetActiveRequest, UpdateCustomerRequest

settings = load_settings()
engine = build_engine(settings)
require_authenticated, require_admin = make_auth_dependencies(settings)

app = FastAPI(title="Nagalakshmi Customer Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

repo = PostgresCustomerRepository(engine)
access_provider: AccessProvider = NoopAccessProvider()


@app.get("/customers", response_model=PagedCustomers)
def list_customers(
    query: Optional[str] = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(5, ge=1, le=100),
    _admin: dict = Depends(require_admin),
):
    items, total = repo.list(query, page, pageSize)
    return PagedCustomers(items=[Customer(**i) for i in items], total=total)


@app.get("/customers/{customer_id}", response_model=Customer)
def get_customer(customer_id: str, user: dict = Depends(require_authenticated)):
    # Admin can look up anyone; a customer can only fetch their own profile —
    # this is the "get customer" call the Home page's hamburger click uses.
    if user.get("role") == "customer" and user.get("sub") != customer_id:
        raise HTTPException(status_code=403, detail="You can only view your own profile.")

    customer = repo.get(customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return Customer(**customer)


@app.post("/customers", response_model=Customer, status_code=201)
def create_customer(body: CreateCustomerRequest, _admin: dict = Depends(require_admin)):
    try:
        customer = repo.create(body.id, body.first_name, body.last_name, body.email, body.contact_number)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

    # New customers start active — reuse the same access-grant path the onboard toggle uses.
    access_provider.enable(customer["id"])
    return Customer(**customer)


@app.put("/customers/{customer_id}", response_model=Customer)
def update_customer(customer_id: str, body: UpdateCustomerRequest, _admin: dict = Depends(require_admin)):
    customer = repo.update(customer_id, body.first_name, body.last_name, body.email, body.contact_number)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return Customer(**customer)


@app.delete("/customers/{customer_id}", status_code=204)
def delete_customer(customer_id: str, _admin: dict = Depends(require_admin)):
    try:
        deleted = repo.delete(customer_id)
    except CustomerInUseError as e:
        raise HTTPException(status_code=409, detail=str(e))
    if not deleted:
        raise HTTPException(status_code=404, detail="Customer not found.")
    access_provider.disable(customer_id)


@app.patch("/customers/{customer_id}/status", response_model=Customer)
def set_customer_active(customer_id: str, body: SetActiveRequest, _admin: dict = Depends(require_admin)):
    customer = repo.set_active(customer_id, body.active)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")

    (access_provider.enable if body.active else access_provider.disable)(customer_id)
    return Customer(**customer)


# lifespan="off": no startup/shutdown events to run, skip the ASGI lifespan
# protocol entirely. api_gateway_base_path: only set if API Gateway sends a
# stage prefix (e.g. a REST API without a custom domain) — see utils/config.py.
handler = Mangum(app, lifespan="off", api_gateway_base_path=settings.api_gateway_base_path)
