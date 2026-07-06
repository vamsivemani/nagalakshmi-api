"""
Single-step database initializer: creates the entities schema/tables (if not
already present) and inserts the standard set of sample data — 10 customers,
each with 3-4 orders, each order with 1-2 line items, across all 6 statuses.

One script, one run: DDL + sample data together. Idempotent — the schema
part is safe to re-run against a database that already has it (CREATE ...
IF NOT EXISTS throughout), and the sample-data part only inserts if
entities.orders is currently empty, so re-running against an already-seeded
database is a no-op rather than piling on duplicate orders.

Usage:
    DATABASE_URL=postgresql://user:pass@host:5432/dbname python3 init_db.py

No passwords stored anywhere — auth-service checks the interim scheme
(customer_id + "default", or "admin"/"admin") in code, not against the DB.
"""

import os
import sys
from datetime import date, timedelta

import psycopg2

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    sys.exit("Set DATABASE_URL before running init_db.py")

DDL = """
CREATE SCHEMA IF NOT EXISTS entities;

CREATE TABLE IF NOT EXISTS entities.customer (
    customer_id     TEXT PRIMARY KEY,
    contact_number  TEXT,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    full_name       TEXT GENERATED ALWAYS AS (first_name || ' ' || last_name) STORED,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    create_date     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_updated    TIMESTAMPTZ NOT NULL DEFAULT now(),
    email           TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS entities.status_lookup (
    status TEXT PRIMARY KEY
);

CREATE SEQUENCE IF NOT EXISTS entities.order_id_seq START WITH 5000;

CREATE TABLE IF NOT EXISTS entities.orders (
    order_id        TEXT PRIMARY KEY,
    create_date     TIMESTAMPTZ NOT NULL DEFAULT now(),
    state           TEXT NOT NULL DEFAULT 'Open' CHECK (state IN ('Open', 'Closed')),
    status          TEXT NOT NULL REFERENCES entities.status_lookup(status),
    last_updated    TIMESTAMPTZ NOT NULL DEFAULT now(),
    customer_id     TEXT NOT NULL REFERENCES entities.customer(customer_id)
    -- Deliberately no ON DELETE CASCADE here: deleting a customer with existing
    -- orders is rejected by customer-service (409) rather than silently wiping
    -- their order history. See order_details below for the contrasting case.
);

-- Line items for an order.
CREATE TABLE IF NOT EXISTS entities.order_details (
    line_item_id  SERIAL PRIMARY KEY,
    item_name     TEXT NOT NULL,
    description   TEXT,
    unit          TEXT,
    quantity      INT NOT NULL CHECK (quantity > 0),
    order_id      TEXT NOT NULL REFERENCES entities.orders(order_id) ON DELETE CASCADE
    -- CASCADE here is intentional: deleting an order should always take its
    -- own line items with it — no separate "are you sure" needed, unlike
    -- customer deletion above.
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON entities.orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_create_date ON entities.orders(create_date DESC);
CREATE INDEX IF NOT EXISTS idx_order_details_order_id ON entities.order_details(order_id);
"""

# --- IAM database auth (Lambda/RDS only — not run by this script) ---
# Run once against RDS, as the master user, after creating the app's DB user:
#   CREATE USER app_user WITH LOGIN;
#   GRANT rds_iam TO app_user;
#   GRANT USAGE ON SCHEMA entities TO app_user;
#   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA entities TO app_user;
#   GRANT USAGE ON ALL SEQUENCES IN SCHEMA entities TO app_user;
# Then grant the Lambda execution role an IAM policy allowing:
#   rds-db:connect on arn:aws:rds-db:<region>:<account-id>:dbuser:<resource-id>/app_user

CUSTOMERS = [
    ("CUST-1001", "+1-202-555-0101", "Sharath", "Kumar", "sharathkumarkondla@gmail.com", True),
    ("CUST-1002", "+1-202-555-0102", "Meera", "Iyer", "meera.iyer@example.com", True),
    ("CUST-1003", "+1-202-555-0103", "David", "Okoro", "d.okoro@example.com", False),
    ("CUST-1004", "+1-202-555-0104", "Priya", "Nair", "priya.nair@example.com", True),
    ("CUST-1005", "+1-202-555-0105", "Tom", "Becker", "tom.becker@example.com", True),
    ("CUST-1006", "+1-202-555-0106", "Aisha", "Bello", "aisha.bello@example.com", True),
    ("CUST-1007", "+1-202-555-0107", "Wei", "Zhang", "wei.zhang@example.com", True),
    ("CUST-1008", "+1-202-555-0108", "Lucas", "Silva", "lucas.silva@example.com", False),
    ("CUST-1009", "+1-202-555-0109", "Fatima", "Noor", "fatima.noor@example.com", True),
    ("CUST-1010", "+1-202-555-0110", "Ken", "Watanabe", "ken.watanabe@example.com", True),
]

STATUSES = ["Pending", "Processing", "Shipped", "Delivered", "Cancelled", "Returned"]
ITEM_CATALOG = [
    "Wireless Mouse", "Mechanical Keyboard", "USB-C Hub", "Monitor Stand", "Desk Lamp",
    "Webcam 1080p", "Bluetooth Speaker", "Ergonomic Chair", "Noise Cancelling Headphones",
    "Portable SSD 1TB", "Laptop Sleeve", "Desk Mat",
]
ORDERS_PER_CUSTOMER = [4, 3, 3, 4, 3, 4, 3, 3, 4, 3]


def seed_customers(cur) -> None:
    for status in STATUSES:
        cur.execute(
            "INSERT INTO entities.status_lookup (status) VALUES (%s) ON CONFLICT (status) DO NOTHING",
            (status,),
        )

    for customer_id, contact_number, first_name, last_name, email, is_active in CUSTOMERS:
        cur.execute(
            """
            INSERT INTO entities.customer
                (customer_id, contact_number, first_name, last_name, is_active, email)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (customer_id) DO NOTHING
            """,
            (customer_id, contact_number, first_name, last_name, is_active, email),
        )


def seed_orders(cur) -> None:
    days_ago = 5
    status_cursor = 0
    item_seq = 0

    for i, (customer_id, *_rest) in enumerate(CUSTOMERS):
        for _ in range(ORDERS_PER_CUSTOMER[i]):
            cur.execute("SELECT 'ORD-' || nextval('entities.order_id_seq')")
            order_id = cur.fetchone()[0]

            order_date = date.today() - timedelta(days=days_ago)
            days_ago += 11
            status = STATUSES[status_cursor % len(STATUSES)]
            status_cursor += 1
            state = "Closed" if status in ("Delivered", "Cancelled", "Returned") else "Open"

            cur.execute(
                "INSERT INTO entities.orders (order_id, create_date, state, status, customer_id) "
                "VALUES (%s, %s, %s, %s, %s)",
                (order_id, order_date, state, status, customer_id),
            )

            item_count = 1 if item_seq % 2 == 0 else 2
            for _ in range(item_count):
                item_name = ITEM_CATALOG[item_seq % len(ITEM_CATALOG)]
                quantity = (item_seq % 3) + 1
                item_seq += 1
                cur.execute(
                    "INSERT INTO entities.order_details (item_name, quantity, order_id) VALUES (%s, %s, %s)",
                    (item_name, quantity, order_id),
                )


def main() -> None:
    conn = psycopg2.connect(DATABASE_URL)
    try:
        with conn.cursor() as cur:
            cur.execute(DDL)
            seed_customers(cur)

            cur.execute("SELECT count(*) FROM entities.orders")
            (existing_orders,) = cur.fetchone()
            if existing_orders == 0:
                seed_orders(cur)
                print("Schema created (or already present) and sample data inserted: "
                      "10 customers, orders + order_details across all 6 statuses.")
            else:
                print(f"Schema created (or already present). Sample data skipped — "
                      f"entities.orders already has {existing_orders} row(s).")

        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
