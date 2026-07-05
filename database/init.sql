-- Nagalakshmi API schema. Idempotent — safe to run against a fresh database
-- (new RDS instance) or re-run against one that already has it.
-- See ../docs/... (README) for which service owns which table.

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

-- Line items for an order. Renamed/expanded from the earlier "items" table
-- (line_id -> line_item_id, name -> item_name, + description, + unit).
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

-- Seed the fixed set of valid order statuses (idempotent).
INSERT INTO entities.status_lookup (status)
VALUES ('Pending'), ('Processing'), ('Shipped'), ('Delivered'), ('Cancelled'), ('Returned')
ON CONFLICT (status) DO NOTHING;

-- --- IAM database auth (Lambda/RDS only — no-op locally) ---
-- Run once against RDS, as the master user, after creating the app's DB user:
--   CREATE USER app_user WITH LOGIN;
--   GRANT rds_iam TO app_user;
--   GRANT USAGE ON SCHEMA entities TO app_user;
--   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA entities TO app_user;
--   GRANT USAGE ON ALL SEQUENCES IN SCHEMA entities TO app_user;
-- Then grant the Lambda execution role an IAM policy allowing:
--   rds-db:connect on arn:aws:rds-db:<region>:<account-id>:dbuser:<resource-id>/app_user
