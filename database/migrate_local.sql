-- One-time migration for the existing local DB (from the ERP session) onto
-- the new order_details schema in init.sql. Renames instead of drop+recreate
-- so the existing seeded/test data (customers, orders, items) survives.
-- Safe to re-run.

ALTER TABLE IF EXISTS entities.items RENAME TO order_details;
ALTER TABLE IF EXISTS entities.order_details RENAME COLUMN line_id TO line_item_id;
ALTER TABLE IF EXISTS entities.order_details RENAME COLUMN name TO item_name;
ALTER TABLE entities.order_details ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE entities.order_details ADD COLUMN IF NOT EXISTS unit TEXT;

-- Table rename doesn't rename the FK constraint itself — drop the old
-- (still-named "items_order_id_fkey") one and add it back with CASCADE,
-- which the original schema didn't have.
ALTER TABLE entities.order_details DROP CONSTRAINT IF EXISTS items_order_id_fkey;
ALTER TABLE entities.order_details
    ADD CONSTRAINT order_details_order_id_fkey
    FOREIGN KEY (order_id) REFERENCES entities.orders(order_id) ON DELETE CASCADE;

CREATE SEQUENCE IF NOT EXISTS entities.order_id_seq START WITH 5000;
