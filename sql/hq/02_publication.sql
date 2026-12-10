-- HQ Node (hq_db) Logical Replication Publication
-- Publishes global replicated tables (branches, book_catalog) to all branch subscribers.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_publication WHERE pubname = 'hq_catalog_pub'
    ) THEN
        CREATE PUBLICATION hq_catalog_pub FOR TABLE branches, book_catalog;
    END IF;
END
$$;
