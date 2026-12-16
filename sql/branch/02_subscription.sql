-- Branch Node ({NODE_NAME}) Logical Replication Subscription
-- Subscribes to HQ publication hq_catalog_pub (branches, book_catalog).
-- Executed outside a transaction block (autocommit=True) by setup.py.

CREATE SUBSCRIPTION {SUB_NAME}
    CONNECTION 'host={HQ_HOST} port={HQ_PORT} dbname=dlms user=postgres password=postgres'
    PUBLICATION hq_catalog_pub
    WITH (copy_data = true, create_slot = true, enabled = true);
