from typing import List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .base import OrderItemInput, OrderItemRecord, OrderRecord, OrderRepository

CLOSED_STATUSES = {"Delivered", "Cancelled", "Returned"}

_ORDER_COLUMNS = """
    o.order_id, to_char(o.create_date, 'YYYY-MM-DD') AS order_date, o.status, o.customer_id,
    string_agg(d.item_name || ' x' || d.quantity, ', ' ORDER BY d.line_item_id) AS details
"""


def _order_row_to_record(row) -> OrderRecord:
    return {
        "id": row["order_id"],
        "date": row["order_date"],
        "details": row["details"] or "",
        "status": row["status"],
        "customer_id": row["customer_id"],
    }


def _item_row_to_record(row) -> OrderItemRecord:
    return {
        "line_item_id": row["line_item_id"],
        "item_name": row["item_name"],
        "description": row["description"],
        "unit": row["unit"],
        "quantity": row["quantity"],
    }


class PostgresOrderRepository(OrderRepository):
    def __init__(self, engine: Engine):
        self._engine = engine

    def list_for_customer(
        self, customer_id: str, query: Optional[str], page: int, page_size: int
    ) -> Tuple[List[OrderRecord], int]:
        where = "WHERE o.customer_id = :cid"
        params = {"cid": customer_id}
        if query:
            where += " AND o.order_id ILIKE :q"
            params["q"] = f"%{query}%"

        with self._engine.connect() as conn:
            total = conn.execute(text(f"SELECT count(*) FROM entities.orders o {where}"), params).scalar_one()
            rows = (
                conn.execute(
                    text(
                        f"""
                        SELECT {_ORDER_COLUMNS}
                        FROM entities.orders o
                        LEFT JOIN entities.order_details d ON d.order_id = o.order_id
                        {where}
                        GROUP BY o.order_id, o.create_date, o.status, o.customer_id
                        ORDER BY o.create_date DESC, o.order_id
                        OFFSET :offset LIMIT :limit
                        """
                    ),
                    {**params, "offset": (page - 1) * page_size, "limit": page_size},
                )
                .mappings()
                .all()
            )
        return [_order_row_to_record(r) for r in rows], total

    def get_order(self, order_id: str) -> Optional[OrderRecord]:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    text(
                        f"""
                        SELECT {_ORDER_COLUMNS}
                        FROM entities.orders o
                        LEFT JOIN entities.order_details d ON d.order_id = o.order_id
                        WHERE o.order_id = :id
                        GROUP BY o.order_id, o.create_date, o.status, o.customer_id
                        """
                    ),
                    {"id": order_id},
                )
                .mappings()
                .first()
            )
        return _order_row_to_record(row) if row else None

    def create_order(self, customer_id: str, status: str, items: List[OrderItemInput]) -> OrderRecord:
        state = "Closed" if status in CLOSED_STATUSES else "Open"
        with self._engine.begin() as conn:
            # engine.begin() opens one transaction for this whole block — any
            # exception (a bad item, a constraint violation) rolls back every
            # statement here, including the order insert. No manual BEGIN/COMMIT/
            # ROLLBACK needed; this is SQLAlchemy's declarative equivalent.
            order_id = conn.execute(text("SELECT 'ORD-' || nextval('entities.order_id_seq')")).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO entities.orders (order_id, state, status, customer_id) "
                    "VALUES (:id, :state, :status, :cid)"
                ),
                {"id": order_id, "state": state, "status": status, "cid": customer_id},
            )
            for item in items:
                conn.execute(
                    text(
                        "INSERT INTO entities.order_details (item_name, description, unit, quantity, order_id) "
                        "VALUES (:item_name, :description, :unit, :quantity, :order_id)"
                    ),
                    {**item, "order_id": order_id},
                )
        return self.get_order(order_id)

    def delete_order(self, order_id: str) -> bool:
        with self._engine.begin() as conn:
            result = conn.execute(text("DELETE FROM entities.orders WHERE order_id = :id"), {"id": order_id})
            return result.rowcount > 0

    def get_status_options(self) -> List[str]:
        with self._engine.connect() as conn:
            rows = conn.execute(text("SELECT status FROM entities.status_lookup ORDER BY status")).all()
        return [r[0] for r in rows]

    def is_valid_status(self, status: str) -> bool:
        with self._engine.connect() as conn:
            row = conn.execute(text("SELECT 1 FROM entities.status_lookup WHERE status = :s"), {"s": status}).first()
        return row is not None

    def update_status(self, order_id: str, status: str) -> Optional[OrderRecord]:
        state = "Closed" if status in CLOSED_STATUSES else "Open"
        with self._engine.begin() as conn:
            updated = conn.execute(
                text(
                    "UPDATE entities.orders SET status = :status, state = :state, last_updated = now() "
                    "WHERE order_id = :id RETURNING order_id"
                ),
                {"status": status, "state": state, "id": order_id},
            ).first()
        return self.get_order(order_id) if updated else None

    def is_customer_active(self, customer_id: str) -> Optional[bool]:
        with self._engine.connect() as conn:
            row = conn.execute(
                text("SELECT is_active FROM entities.customer WHERE customer_id = :id"), {"id": customer_id}
            ).first()
        return None if row is None else bool(row[0])

    def list_items(self, order_id: str) -> List[OrderItemRecord]:
        with self._engine.connect() as conn:
            rows = (
                conn.execute(
                    text(
                        "SELECT line_item_id, item_name, description, unit, quantity FROM entities.order_details "
                        "WHERE order_id = :id ORDER BY line_item_id"
                    ),
                    {"id": order_id},
                )
                .mappings()
                .all()
            )
        return [_item_row_to_record(r) for r in rows]

    def add_items(self, order_id: str, items: List[OrderItemInput]) -> List[OrderItemRecord]:
        inserted_ids: List[int] = []
        with self._engine.begin() as conn:
            for item in items:
                line_item_id = conn.execute(
                    text(
                        "INSERT INTO entities.order_details (item_name, description, unit, quantity, order_id) "
                        "VALUES (:item_name, :description, :unit, :quantity, :order_id) "
                        "RETURNING line_item_id"
                    ),
                    {**item, "order_id": order_id},
                ).scalar_one()
                inserted_ids.append(line_item_id)

        with self._engine.connect() as conn:
            rows = (
                conn.execute(
                    text(
                        "SELECT line_item_id, item_name, description, unit, quantity FROM entities.order_details "
                        "WHERE line_item_id = ANY(:ids) ORDER BY line_item_id"
                    ),
                    {"ids": inserted_ids},
                )
                .mappings()
                .all()
            )
        return [_item_row_to_record(r) for r in rows]

    def update_item(self, order_id: str, line_item_id: int, item: OrderItemInput) -> Optional[OrderItemRecord]:
        with self._engine.begin() as conn:
            row = (
                conn.execute(
                    text(
                        "UPDATE entities.order_details SET item_name = :item_name, description = :description, "
                        "unit = :unit, quantity = :quantity "
                        "WHERE line_item_id = :line_item_id AND order_id = :order_id "
                        "RETURNING line_item_id, item_name, description, unit, quantity"
                    ),
                    {**item, "line_item_id": line_item_id, "order_id": order_id},
                )
                .mappings()
                .first()
            )
        return _item_row_to_record(row) if row else None

    def delete_item(self, order_id: str, line_item_id: int) -> bool:
        with self._engine.begin() as conn:
            result = conn.execute(
                text("DELETE FROM entities.order_details WHERE line_item_id = :id AND order_id = :order_id"),
                {"id": line_item_id, "order_id": order_id},
            )
            return result.rowcount > 0
