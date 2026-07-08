# Architecture Reference

Read this before making a change to this repo — it maps "kind of change" to
"file(s) to touch" so requests land in the right place on the first pass.
**Whenever a change alters anything described here (new service, new shared
util, a rule in the tables below, a decision under "Decisions"), update the
relevant section in the same change.** This file is the source of truth for
how the system fits together — README.md covers running/deploying it.

## Services

| Service | Port (local) | Owns (tables) | Entry point |
|---|---|---|---|
| auth-service | 8001 | none (reads `entities.customer` for login only) | `api/services/auth-service/app/main.py` |
| customer-service | 8002 | `entities.customer` | `api/services/customer-service/app/main.py` |
| order-service | 8003 | `entities.orders`, `entities.order_details`, `entities.status_lookup` | `api/services/order-service/app/main.py` |

Each service is its own FastAPI app, deployed as its own Lambda function
(`nagalakshmi-<service>`), wrapped by `Mangum` at the bottom of `main.py`.
No API Gateway is provisioned by anything in this repo — it's assumed to
already exist in front of these Lambdas (see "Auth model" below).

## Shared code (`api/utils/`)

| File | Purpose |
|---|---|
| `config.py` | `Settings` dataclass + `load_settings()`. Every setting is env-var driven, loaded once per service at startup via `.env` (local) or the Lambda's configured environment variables (deployed). |
| `db.py` | `build_engine(settings)` — returns a SQLAlchemy engine. Two modes switched by `DB_AUTH_MODE`: `password` (static creds, local dev) or `iam` (no password; mints a short-lived RDS IAM auth token per connection via boto3). |
| `security.py` | **Interim, pre-Cognito** custom JWT (HS256, shared `JWT_SECRET`). `create_access_token`/`decode_access_token` + `make_auth_dependencies()` → `(require_authenticated, require_admin)`. Only `auth-service` still imports this. |
| `cognito_authz.py` | **Current** authorization for customer-service and order-service. Assumes a Cognito JWT authorizer on API Gateway already verified the token; reads the already-verified claims out of the raw Lambda event and enforces group membership + resource ownership. See "Auth model" below. |

## Auth model (transitional — two mechanisms coexist right now)

1. **auth-service** — unchanged, interim scheme. `POST /auth/login` takes a
   username/password, checked by `auth_backend.py`'s `LocalAuthBackend`
   (`admin`/`admin` hardcoded; any `customer_id` + literal password
   `default`, checked against `entities.customer` for existence +
   `is_active`). On success it self-issues a custom JWT via
   `utils/security.py`. A `CognitoAuthBackend` placeholder class exists
   (`auth_backend.py`) but raises `NotImplementedError` — not wired up.

2. **customer-service & order-service** — assume requests arrive through
   API Gateway with a **Cognito JWT authorizer** already attached, which
   validates the token's signature/issuer/expiry before the request ever
   reaches the Lambda. These services never verify a signature themselves;
   `utils/cognito_authz.py` just reads the verified claims out of
   `request.scope["aws.event"]["requestContext"]["authorizer"]` (handles
   both HTTP API and REST API event shapes) and checks:
   - `cognito:groups` claim contains `"admin"` → unrestricted access.
   - otherwise, the Cognito **username** claim must equal the `customer_id`
     of the resource being accessed (ownership check) — see
     `CurrentUser.customer_id`, `require_self_or_admin`,
     `assert_self_or_admin`.

   **This assumes a customer's Cognito username equals their business
   `customer_id`.** If Cognito users are provisioned with a different
   username scheme, `get_current_user()` in `cognito_authz.py` is the one
   place to change (e.g. read a custom attribute like `custom:customer_id`
   instead of `username`/`cognito:username`).

⚠️ **These two mechanisms are not unified yet.** A JWT that auth-service
issues today will NOT satisfy customer-service/order-service's expectations
(it's not a Cognito token, and there's no Cognito authorizer validating it
in local dev). Finishing the migration means either (a) implementing
`CognitoAuthBackend` and having the frontend get tokens from Cognito
directly (bypassing `/auth/login` for real auth, keeping it only if still
useful for something), or (b) some bridging step — not decided yet, ask
before assuming either direction.

## Authorization rules (as implemented, not aspirational)

| Endpoint | Admin (Cognito group) | Customer (Cognito group) |
|---|---|---|
| `GET /customers` | all customers | — (403) |
| `GET /customers/{id}` | any | only own `{id}` |
| `POST/PUT/DELETE /customers`, `PATCH .../status` | yes | — (403) |
| `GET /customers/{id}/orders` | any, unscoped | only own `{id}`; also 401s if `is_active` is false (live revocation, not just at login) |
| `POST /customers/{id}/orders`, `DELETE /orders/{id}` | yes | — (403) |
| `GET /order-statuses` | yes | yes (no group restriction — reference data) |
| `PATCH /orders/{id}/status` | any order | — (403) |
| `GET /orders/{id}/items` | any order | only if the order's `customer_id` matches their own |
| `POST/PUT/DELETE .../items...` | yes | — (403) |

Known gap (not yet fixed, flagged for whoever picks it up): `GET
/customers/{id}` and `GET /orders/{id}/items` check ownership but don't
re-check `is_active` the way `list_orders` and auth-service's `/auth/me`
do — a revoked customer's still-valid token can still hit those two until
it naturally expires.

## Database

- **Access mode**: `DB_AUTH_MODE=iam` for all three services. No password
  anywhere — `db.py` mints a 15-minute RDS IAM auth token per physical
  connection via the Lambda execution role's `rds-db:connect` permission.
- **Shared DB user — intentional**: all three services connect as the
  **same** Postgres user, `lambda_user` (decided 2026-07-09, overriding an
  earlier suggestion to give each service its own least-privilege DB user).
  **Tradeoff being accepted**: IAM auth only gates *which Lambda role can
  connect as which DB user* — it says nothing about table privileges. With
  one shared user, a compromised order-service Lambda can reach
  customer-service's tables at the DB layer (Postgres `GRANT`s on
  `lambda_user`, not IAM, are the only thing stopping it). If that
  isolation is ever wanted later, revisit this decision — it means
  provisioning per-service DB users + per-Lambda IAM policies scoped to
  `rds-db:connect` on each one individually.
- **Real values** (host, region, user, db name) live in each service's
  gitignored `.env` — never commit them (see `.env.example` for the
  template shape). The same values must also be set on each deployed
  Lambda function's environment configuration — see README.md's "Setting
  Lambda environment variables".
- **Schema**: `entities.customer`, `entities.orders`, `entities.order_details`,
  `entities.status_lookup` — created/seeded by `database/init_db.py`
  (idempotent).

## Deployment

- `deploy.sh` updates **Lambda code only** (per-service zip: `app/` + a
  copy of `api/utils/` as a sibling `utils/` package + deps built for
  arm64/Python 3.12). It does not touch env vars, IAM role, memory,
  timeout, or VPC config — those are set once, separately.
- API Gateway itself (routes, the Cognito JWT authorizer, CORS) is assumed
  to already exist in front of these Lambdas — nothing in this repo
  provisions it.

## Quick index — "what do I touch for X?"

| Change | File(s) |
|---|---|
| Add/change an endpoint's behavior | `api/services/<service>/app/main.py` |
| Change who can call an endpoint (role/ownership rule) | the endpoint's `Depends(...)` in `main.py`; change the rule itself in `api/utils/cognito_authz.py` |
| Add a new Cognito group or a new kind of ownership check | `api/utils/cognito_authz.py` |
| Change DB connection / auth mode | `api/utils/db.py`, `api/utils/config.py`, each service's `.env` |
| Add/modify a table or seed data | `database/init_db.py` (`migrate_local.sql` for one-off local migrations) |
| Change request/response shape | `api/services/<service>/app/schemas.py` |
| Change a DB query or persistence detail | `api/services/<service>/app/repositories/postgres.py` (interface in `repositories/base.py`) |
| Change login/credential logic | `api/services/auth-service/app/auth_backend.py` |
| Change interim JWT issuing/verification (auth-service only) | `api/utils/security.py` |
| Change Lambda packaging or deploy steps | `deploy.sh` |
| Frontend-facing endpoint contract | `ERP/docs/API_PLAN.md` (lives in the separate `ERP` project) |
