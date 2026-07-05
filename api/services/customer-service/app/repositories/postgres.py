from typing import List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from .base import AccessProvider, CustomerInUseError, CustomerRecord, CustomerRepository


def _row_to_record(row) -> CustomerRecord:
    return {"id": row["customer_id"], "name": row["full_name"], "email": row["email"], "active": row["is_active"]}


class PostgresCustomerRepository(CustomerRepository):
    def __init__(self, engine: Engine):
        self._engine = engine

    def list(self, query: Optional[str], page: int, page_size: int) -> Tuple[List[CustomerRecord], int]:
        where = "WHERE customer_id ILIKE :q" if query else ""
        params = {"q": f"%{query}%"} if query else {}

        with self._engine.connect() as conn:
            total = conn.execute(text(f"SELECT count(*) FROM entities.customer {where}"), params).scalar_one()
            rows = (
                conn.execute(
                    text(
                        f"SELECT customer_id, full_name, email, is_active FROM entities.customer {where} "
                        "ORDER BY create_date DESC, customer_id OFFSET :offset LIMIT :limit"
                    ),
                    {**params, "offset": (page - 1) * page_size, "limit": page_size},
                )
                .mappings()
                .all()
            )
        return [_row_to_record(r) for r in rows], total

    def get(self, customer_id: str) -> Optional[CustomerRecord]:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    text(
                        "SELECT customer_id, full_name, email, is_active FROM entities.customer "
                        "WHERE customer_id = :id"
                    ),
                    {"id": customer_id},
                )
                .mappings()
                .first()
            )
        return _row_to_record(row) if row else None

    def create(
        self, customer_id: str, first_name: str, last_name: str, email: str, contact_number: Optional[str]
    ) -> CustomerRecord:
        with self._engine.begin() as conn:
            existing = conn.execute(
                text("SELECT 1 FROM entities.customer WHERE lower(customer_id) = lower(:id)"), {"id": customer_id}
            ).first()
            if existing:
                raise ValueError(f'Customer ID "{customer_id}" is already in use.')

            row = (
                conn.execute(
                    text(
                        "INSERT INTO entities.customer "
                        "(customer_id, first_name, last_name, email, contact_number, is_active) "
                        "VALUES (:id, :first_name, :last_name, :email, :contact_number, true) "
                        "RETURNING customer_id, full_name, email, is_active"
                    ),
                    {
                        "id": customer_id,
                        "first_name": first_name,
                        "last_name": last_name,
                        "email": email,
                        "contact_number": contact_number,
                    },
                )
                .mappings()
                .first()
            )
        return _row_to_record(row)

    def update(
        self, customer_id: str, first_name: str, last_name: str, email: str, contact_number: Optional[str]
    ) -> Optional[CustomerRecord]:
        with self._engine.begin() as conn:
            row = (
                conn.execute(
                    text(
                        "UPDATE entities.customer SET "
                        "first_name = :first_name, last_name = :last_name, "
                        "email = :email, contact_number = :contact_number, last_updated = now() "
                        "WHERE customer_id = :id "
                        "RETURNING customer_id, full_name, email, is_active"
                    ),
                    {
                        "id": customer_id,
                        "first_name": first_name,
                        "last_name": last_name,
                        "email": email,
                        "contact_number": contact_number,
                    },
                )
                .mappings()
                .first()
            )
        return _row_to_record(row) if row else None

    def delete(self, customer_id: str) -> bool:
        try:
            with self._engine.begin() as conn:
                result = conn.execute(
                    text("DELETE FROM entities.customer WHERE customer_id = :id"), {"id": customer_id}
                )
                return result.rowcount > 0
        except IntegrityError as e:
            # FK from entities.orders.customer_id — deliberately NOT cascaded (unlike
            # order -> order_details), since silently destroying a customer's whole
            # order history is a much bigger data-loss risk than deleting line items.
            raise CustomerInUseError(
                f'Cannot delete "{customer_id}" — they have existing orders. Offboard them instead, '
                "or delete their orders first if this is intentional."
            ) from e

    def set_active(self, customer_id: str, active: bool) -> Optional[CustomerRecord]:
        with self._engine.begin() as conn:
            row = (
                conn.execute(
                    text(
                        "UPDATE entities.customer SET is_active = :active, last_updated = now() "
                        "WHERE customer_id = :id "
                        "RETURNING customer_id, full_name, email, is_active"
                    ),
                    {"active": active, "id": customer_id},
                )
                .mappings()
                .first()
            )
        return _row_to_record(row) if row else None


class NoopAccessProvider(AccessProvider):
    """Cognito isn't wired up yet — these are deliberate no-ops. The routes
    already call enable()/disable() at the right moments, so plugging in a
    real CognitoAccessProvider later is a one-line swap, not a route rewrite."""

    def enable(self, customer_id: str) -> None:
        pass

    def disable(self, customer_id: str) -> None:
        pass
