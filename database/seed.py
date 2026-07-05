"""
Seeds entities.customer / orders / order_details / status_lookup with
realistic relational test data: 10 customers, each with 3-4 orders, each
order with 1-2 line items. Idempotent (ON CONFLICT DO NOTHING) — safe for a
fresh database or one that already has this data.

Usage:
    DATABASE_URL=postgresql://user:pass@host:5432/dbname python seed.py

No passwords stored anywhere — auth-service checks the interim scheme
(customer_id + "default", or "admin"/"admin") in code, not against the DB.
"""

import os
import sys
from datetime import date, timedelta

import psycopg2

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    sys.exit("Set DATABASE_URL before running seed.py")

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


def main() -> None:
    conn = psycopg2.connect(DATABASE_URL)
    try:
        with conn.cursor() as cur:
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

        conn.commit()
        print("Seed complete: 10 customers, orders + order_details across all 6 statuses.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
