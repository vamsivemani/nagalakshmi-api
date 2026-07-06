"""Shared settings loader — every service calls load_settings() once at
startup. Local dev uses DB_AUTH_MODE=password (a real password in .env);
Lambda/RDS uses DB_AUTH_MODE=iam (no password stored anywhere — the Lambda
execution role's rds-db:connect permission is used to mint a short-lived
auth token per connection, see db.py)."""

import os
from dataclasses import dataclass
from typing import List, Optional

from dotenv import find_dotenv, load_dotenv

# usecwd=True: search from the process's working directory upward, not from
# this file's location. Each service is run with its own directory as cwd
# (see README.md), so this finds that service's own .env — the default
# behavior would instead search upward from api/utils/, which never reaches
# api/services/<name>/.env since that's not an ancestor path.
load_dotenv(find_dotenv(usecwd=True))


def _env(name: str, default: Optional[str] = None, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value or ""


@dataclass(frozen=True)
class Settings:
    environment: str
    db_auth_mode: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: Optional[str]
    aws_region: str
    jwt_secret: str
    jwt_algorithm: str
    jwt_expiry_minutes: int
    cors_origins: List[str]
    api_gateway_base_path: Optional[str]


def load_settings() -> Settings:
    return Settings(
        environment=_env("ENVIRONMENT", "local"),
        db_auth_mode=_env("DB_AUTH_MODE", "password"),
        db_host=_env("DB_HOST", "localhost"),
        db_port=int(_env("DB_PORT", "5432")),
        db_name=_env("DB_NAME", "postgres"),
        db_user=_env("DB_USER", required=True),
        db_password=os.environ.get("DB_PASSWORD"),
        aws_region=_env("AWS_REGION", "us-east-1"),
        jwt_secret=_env("JWT_SECRET", required=True),
        jwt_algorithm="HS256",
        jwt_expiry_minutes=int(_env("JWT_EXPIRY_MINUTES", "480")),
        cors_origins=_env("CORS_ORIGINS", "http://localhost:5173").split(","),
        # Only needed if API Gateway sends requests with a stage prefix in the path
        # (e.g. REST API without a custom domain: /prod/auth/login) — set this to
        # "/prod" so Mangum strips it before FastAPI's router sees the path. Leave
        # unset for HTTP APIs with $default stage, or a custom domain mapped at "/".
        api_gateway_base_path=os.environ.get("API_GATEWAY_BASE_PATH") or None,
    )
