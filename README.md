# nagalakshmi-api

Three FastAPI microservices (auth, customer, order), sharing common code via `api/utils/`, deployable to existing Lambda functions via `deploy.sh`, backed by Postgres (local) or RDS (IAM auth).

This README covers running/deploying the code. For how the pieces fit together — service responsibilities, the auth model, authorization rules, and a "what file do I touch for X" index — see [ARCHITECTURE.md](ARCHITECTURE.md).

## Layout

```
api/
  utils/                  # shared: config loader, DB engine factory (password or IAM-token auth), JWT
  services/
    auth-service/app/     # login, logout, me
    customer-service/app/ # customer CRUD
    order-service/app/    # order + order_details (line item) CRUD, transactional
database/
  init_db.py              # one-shot: creates schema (idempotent) + inserts 10 test customers/orders/items
  migrate_local.sql        # one-time migration for the pre-existing local dev DB
deploy.sh                 # updates existing Lambda functions' code only
```

Each service's `app/` imports shared code as `from utils.x import y` — not `from api.utils.x import y`. That's deliberate: it's the same import whether running locally (via `PYTHONPATH`, below) or deployed (where `deploy.sh` copies `api/utils/` into the zip as a sibling `utils/` package next to `app/`). One import path, two environments.

## Local development

1. **Database** — point at your local Postgres (or RDS):
   ```bash
   DATABASE_URL="$DATABASE_URL" python3 database/init_db.py   # fresh DB: schema + sample data, one step
   # or, migrating from the earlier ERP-session DB that already has real data:
   psql "$DATABASE_URL" -f database/migrate_local.sql
   ```
   `init_db.py` is idempotent — safe to re-run any time. The schema half is always safe (`CREATE ... IF NOT EXISTS`); the sample-data half only runs if `entities.orders` is currently empty, so re-running against an already-seeded DB does nothing rather than duplicating orders.

2. **Each service** — same pattern for `auth-service`, `customer-service`, `order-service`:
   ```bash
   cd api/services/auth-service
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt   # NOT requirements.txt — see "Dependencies" below
   cp .env.example .env   # fill in DB_USER/DB_PASSWORD; JWT_SECRET must match across all three
   ```

3. **Run** — from inside each service's folder, with `PYTHONPATH` pointing at `api/` so the shared `utils` package resolves:
   ```bash
   cd api/services/auth-service
   PYTHONPATH=../.. .venv/bin/uvicorn app.main:app --port 8001
   # customer-service -> --port 8002, order-service -> --port 8003
   ```

Login (interim scheme, see below): `admin`/`admin` for admin, any seeded `CUST-100x` + `default` for a customer.

## Auth (interim, pre-Cognito)

No passwords stored. `admin`/`admin` is one hardcoded credential; every customer logs in with their `customer_id` and the literal password `default`, checked for existence + `is_active` in `entities.customer`. Swappable later: only `auth-service/app/auth_backend.py` needs a `CognitoAuthBackend` implementing the same `AuthBackend` interface.

## Database config modes

`api/utils/config.py` reads `DB_AUTH_MODE`:

- **`password`** (local dev) — `DB_HOST`/`DB_PORT`/`DB_NAME`/`DB_USER`/`DB_PASSWORD` build a normal connection string.
- **`iam`** (Lambda/RDS) — no password anywhere. `api/utils/db.py` generates a fresh IAM auth token (via boto3, valid 15 minutes) on every new physical connection. Requires:
  - The Lambda execution role has an IAM policy allowing `rds-db:connect` for the target DB user.
  - The DB user was created with `GRANT rds_iam TO <db_user>;` (see the bottom of `database/init.sql`).
  - `AWS_REGION` set in the function's environment.

RDS is live and IAM auth is configured — each service's `.env` (gitignored, not in this repo) has the real `iam` block filled in. All three services deliberately connect as the **same** DB user (`lambda_user`) rather than per-service least-privilege users — see [ARCHITECTURE.md](ARCHITECTURE.md#database) for that decision and the tradeoff it accepts. `.env.example` still documents both modes as a template for anyone setting this up fresh.

## Dependencies

Each service has **two** requirement files:

- **`requirements.txt`** — the Lambda deployment set. This is what `deploy.sh` installs into the zip. Deliberately excludes `uvicorn` — Mangum hands the Lambda event straight to the FastAPI app; the ASGI server is never started in Lambda, so shipping it (and its `[standard]` extras — `uvloop`, `httptools`, `websockets`, `watchfiles`) would just be dead weight in every deploy.
- **`requirements-dev.txt`** — `-r requirements.txt` plus `uvicorn[standard]`, for running locally (step 2/3 above).

`boto3` **is** kept in `requirements.txt` even though Lambda's Python runtimes typically bundle it already — relying on the runtime's implicit version is a real option (saves ~40MB per zip) but ties you to whatever AWS ships, which can change. Bundling it explicitly is the safer default; if you'd rather rely on the runtime's copy, delete the `boto3` line from each service's `requirements.txt` and remove it from `deploy.sh`'s installs.

**Adding a new dependency:** add it to the service's `requirements.txt` (and `requirements-dev.txt` if you also need it locally), then re-run `./deploy.sh` — it reinstalls every dependency fresh into the build dir on each run, so nothing extra is needed to pick up a new package. Two things that do need attention:

- **Compiled packages** (anything with a C/Rust extension — `psycopg2-binary` today, also e.g. `numpy`, `pandas`, `cryptography` if you add them later) must match the Lambda runtime's platform. `deploy.sh` already passes `--platform manylinux2014_aarch64 --only-binary=:all:` for this — that's what makes cross-platform installs (building on macOS, targeting Lambda's Linux/arm64) work at all. If a package has no prebuilt wheel for that platform, `pip install` will fail loudly rather than silently installing something that won't run.
- **Package size.** Lambda's direct-upload zip limit is 50MB (250MB unzipped). FastAPI + SQLAlchemy + psycopg2 + boto3 comfortably fit today. If you add something heavy (pandas, numpy, ML libraries), you'll hit that ceiling — at that point the fix is a Lambda Layer or a container-image-based Lambda instead of `deploy.sh`'s zip upload, which is out of scope for this script as written.

## API Gateway

`Mangum` (in each `app/main.py`) auto-detects REST API (v1) and HTTP API (v1/v2) event formats — no per-integration-type code needed either way. Two things to set once you wire it up:

- **Stage prefix.** A REST API without a custom domain sends paths like `/prod/auth/login` — FastAPI's routes are defined without that prefix, so it needs stripping. Set the Lambda's `API_GATEWAY_BASE_PATH` environment variable to your stage (e.g. `/prod`) and `main.py` passes it straight to Mangum. Leave it unset for an HTTP API on `$default`, or a REST API behind a custom domain mapped at `/`.
- **CORS: pick one layer, not both.** FastAPI's `CORSMiddleware` is already configured (via `CORS_ORIGINS`). If API Gateway also has CORS enabled on the route/integration, you can end up with duplicate `Access-Control-Allow-Origin` headers, which browsers reject. Recommendation: leave CORS off in API Gateway and let `CORSMiddleware` handle it — one source of truth, and it already works locally without API Gateway in the picture at all.

## Deploying

```bash
./deploy.sh
```

Updates the code of three **already-existing** Lambda functions — `nagalakshmi-auth-service`, `nagalakshmi-customer-service`, `nagalakshmi-order-service` (rename yours to match, or edit `LAMBDA_PREFIX`/`SERVICES` in `deploy.sh`). Builds each service's dependencies for Python 3.12/arm64 from `requirements.txt` (not `requirements-dev.txt` — see above), bundles them with `app/` + shared `utils/`, zips, and calls `aws lambda update-function-code`.

It also sets **one** piece of configuration — `--architectures arm64` — since that has to match what the dependencies were just built for, or the function fails at invoke time (not at deploy time) with a native-extension mismatch. Everything else (memory, timeout, environment variables, IAM role, VPC) is left alone; set those up once separately (console or `aws lambda update-function-configuration`), including `API_GATEWAY_BASE_PATH` if you need it and `Handler = app.main.handler` on each function.

### Setting Lambda environment variables

`deploy.sh` never touches these — set them once (and again whenever a value changes) via:

```bash
for svc in auth-service customer-service order-service; do
  aws lambda update-function-configuration \
    --function-name "nagalakshmi-$svc" \
    --environment "Variables={ENVIRONMENT=lambda,DB_AUTH_MODE=iam,DB_HOST=<copy-from-your-.env>,DB_PORT=5432,DB_NAME=erp,DB_USER=lambda_user,AWS_REGION=us-east-1,JWT_SECRET=<same-secret-as-.env>,JWT_EXPIRY_MINUTES=480,CORS_ORIGINS=<frontend-origin>}"
done
```

Copy the real `DB_HOST`/`JWT_SECRET` values from your local `.env` rather than hardcoding them here — this file is version-controlled, `.env` isn't. The Lambda execution role for each function also needs an IAM policy granting `rds-db:connect` for `lambda_user` (see [ARCHITECTURE.md](ARCHITECTURE.md#database)).

## API surface

Full endpoint-by-endpoint description lives in the frontend project's docs (`ERP/docs/API_PLAN.md`) — this README only covers running/deploying this code. Summary of what's new in this pass:

- **customer-service:** added `PUT /customers/{id}` (full update) and `DELETE /customers/{id}` (409 if they have existing orders — deliberately not cascaded).
- **order-service:** added `POST /customers/{id}/orders` (create order + initial items, one transaction), `DELETE /orders/{id}` (cascades its `order_details` rows at the DB level), and full CRUD on line items — `GET/POST /orders/{id}/items`, `PUT/DELETE /orders/{id}/items/{line_item_id}`. Multi-row inserts (`create_order`, bulk `add_items`) use `engine.begin()` — SQLAlchemy's declarative transaction block, committing only if every statement inside succeeds, rolling back all of them otherwise. That's the "better way" instead of hand-rolled `BEGIN`/`COMMIT`/`ROLLBACK`.
