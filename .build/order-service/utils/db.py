"""Engine factory shared by every service. Two modes, switched by
Settings.db_auth_mode:

- "password": a normal postgresql+psycopg2 URL with a static password —
  what local dev uses today.
- "iam": no password anywhere. IAM database auth tokens expire after 15
  minutes, so a fresh one is generated on every new physical connection
  (via the `do_connect` event) rather than baked into a static URL — this
  is the AWS-documented pattern for IAM auth with a SQLAlchemy pool.
  Requires the Lambda execution role to have rds-db:connect on the target
  DB user, and boto3 available (already in requirements.txt).
"""

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from .config import Settings


def _generate_iam_token(settings: Settings) -> str:
    import boto3

    client = boto3.client("rds", region_name=settings.aws_region)
    return client.generate_db_auth_token(
        DBHostname=settings.db_host,
        Port=settings.db_port,
        DBUsername=settings.db_user,
    )


def build_engine(settings: Settings) -> Engine:
    if settings.db_auth_mode == "iam":
        url = f"postgresql+psycopg2://{settings.db_user}@{settings.db_host}:{settings.db_port}/{settings.db_name}"
        engine = create_engine(url, pool_pre_ping=True, connect_args={"sslmode": "require"})

        @event.listens_for(engine, "do_connect")
        def _inject_iam_token(dialect, conn_rec, cargs, cparams):
            cparams["password"] = _generate_iam_token(settings)

        return engine

    url = (
        f"postgresql+psycopg2://{settings.db_user}:{settings.db_password or ''}"
        f"@{settings.db_host}:{settings.db_port}/{settings.db_name}"
    )
    return create_engine(url, pool_pre_ping=True)
