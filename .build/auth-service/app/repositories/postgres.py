from typing import Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .base import CredentialStore, CustomerRecord


class PostgresCredentialStore(CredentialStore):
    def __init__(self, engine: Engine):
        self._engine = engine

    def find_customer(self, customer_id: str) -> Optional[CustomerRecord]:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    text(
                        "SELECT customer_id, full_name, email, is_active FROM entities.customer "
                        "WHERE lower(customer_id) = lower(:id)"
                    ),
                    {"id": customer_id},
                )
                .mappings()
                .first()
            )
        if not row:
            return None
        return {"id": row["customer_id"], "name": row["full_name"], "email": row["email"], "is_active": row["is_active"]}
