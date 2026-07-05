from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from utils.config import load_settings
from utils.db import build_engine
from utils.security import create_access_token, make_auth_dependencies

from .auth_backend import AuthBackend, AuthError, LocalAuthBackend
from .repositories.postgres import PostgresCredentialStore
from .schemas import LoginRequest, LoginResponse, UserProfile

settings = load_settings()
engine = build_engine(settings)
require_authenticated, _require_admin = make_auth_dependencies(settings)

app = FastAPI(title="Nagalakshmi Auth Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

credential_store = PostgresCredentialStore(engine)
auth_backend: AuthBackend = LocalAuthBackend(credential_store)


@app.post("/auth/login", response_model=LoginResponse)
def login(body: LoginRequest):
    if not body.username.strip() or not body.password.strip():
        raise HTTPException(status_code=400, detail="Please enter both username and password.")

    try:
        user = auth_backend.authenticate(body.username, body.password)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)

    token = create_access_token(settings, subject=user.id, role=user.role, name=user.name, email=user.email)
    return LoginResponse(token=token, user=user)


@app.post("/auth/logout")
def logout():
    # Stateless JWT by design — nothing to invalidate server-side, the client
    # just discards the token. Offboarding revocation is handled below instead.
    return {"ok": True}


@app.get("/auth/me", response_model=UserProfile)
def me(payload: dict = Depends(require_authenticated)):
    user = UserProfile(id=payload["sub"], name=payload["name"], email=payload["email"], role=payload["role"])
    if user.role == "customer":
        customer = credential_store.find_customer(user.id)
        if not customer or not customer["is_active"]:
            # 401, not 403: the frontend's http client treats 401 as "force logout",
            # which is exactly what an offboarded customer's live session needs.
            raise HTTPException(status_code=401, detail="Your access has been revoked. Contact your administrator.")
    return user


# lifespan="off": no startup/shutdown events to run, skip the ASGI lifespan
# protocol entirely. api_gateway_base_path: only set if API Gateway sends a
# stage prefix (e.g. a REST API without a custom domain) — see utils/config.py.
handler = Mangum(app, lifespan="off", api_gateway_base_path=settings.api_gateway_base_path)
