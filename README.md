# nagalakshmi-api

A standalone FastAPI microservice.

## Structure

```
app/
  api/
    routes/       # one module per resource (health, items, ...)
    router.py     # aggregates routers into a single api_router
  core/
    config.py     # env-based settings (12-factor)
  models/         # ORM/DB models (add SQLAlchemy models here)
  schemas/        # Pydantic request/response models
  services/       # business logic, decoupled from HTTP layer
  main.py         # FastAPI app entrypoint
tests/
```

## Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Docs: http://localhost:8000/docs

## Docker

```bash
docker compose up --build
```

## Tests

```bash
pytest
```

## Microservice conventions

- `GET /api/v1/health` — liveness probe.
- `GET /api/v1/ready` — readiness probe (extend to check DB/downstream deps before serving traffic).
- Config comes entirely from environment variables (see `.env.example`) — no hardcoded values, so the same image runs unchanged across environments.
- Service is stateless; the `items` in-memory store is a placeholder — swap in a real datastore per service.
