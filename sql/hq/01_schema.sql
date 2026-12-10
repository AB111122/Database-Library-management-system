-- HQ Node (hq_db) Core Schema
-- Global replicated master tables, vertical fragment #2 (member_private),
-- fragmentation metadata (fragment_map), audit log, and fallback replication queue.

CREATE EXTENSION IF NOT EXISTS postgres_fdw;

-- 1. Global Master Table (Replicated to all branch nodes)
CREATE TABLE IF NOT EXISTS branches (
    branch_id   INT PRIMARY KEY,
    branch_name VARCHAR(120) NOT NULL,
    city        VARCHAR(80) NOT NULL,
    address     TEXT NOT NULL,
    phone       VARCHAR(30) NOT NULL
);

-- 2. Global Book Catalog (Replicated to all branch nodes)
CREATE TABLE IF NOT EXISTS book_catalog (
    isbn         VARCHAR(20) PRIMARY KEY,
    title        VARCHAR(255) NOT NULL,
    author       VARCHAR(180) NOT NULL,
    category     VARCHAR(80) NOT NULL,
    publisher    VARCHAR(120) NOT NULL,
    publish_year INT NOT NULL CHECK (publish_year BETWEEN 1450 AND 2100)
);

CREATE INDEX IF NOT EXISTS idx_book_catalog_category ON book_catalog (category);
CREATE INDEX IF NOT EXISTS idx_book_catalog_title ON book_catalog (title);

-- 3. Vertical Fragment #2: Private Member Data (Stored ONLY on HQ)
CREATE TABLE IF NOT EXISTS member_private (
    member_id BIGINT PRIMARY KEY,
    email     VARCHAR(150) NOT NULL UNIQUE,
    phone     VARCHAR(30) NOT NULL,
    address   TEXT NOT NULL,
    cnic      VARCHAR(20) NOT NULL UNIQUE
);

-- 4. Fragmentation & Allocation Metadata Catalog (DBA Console)
CREATE TABLE IF NOT EXISTS fragment_map (
    fragment_name        VARCHAR(80) PRIMARY KEY,
    table_name           VARCHAR(80) NOT NULL,
    fragment_type        VARCHAR(20) NOT NULL CHECK (fragment_type IN ('horizontal', 'vertical', 'replicated')),
    predicate_or_columns TEXT NOT NULL,
    allocated_node       VARCHAR(30) NOT NULL,
    description          TEXT NOT NULL
);

-- 5. Node Audit Log
CREATE TABLE IF NOT EXISTS audit_log (
    id         BIGSERIAL PRIMARY KEY,
    node       VARCHAR(20) NOT NULL DEFAULT 'hq_db',
    action     VARCHAR(80) NOT NULL,
    details    TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_hq_audit_created_at ON audit_log (created_at DESC);

-- 6. Fallback Replication Queue (only used if logical replication is unavailable)
CREATE TABLE IF NOT EXISTS replication_queue (
    id            BIGSERIAL PRIMARY KEY,
    table_name    VARCHAR(80) NOT NULL,
    operation     VARCHAR(10) NOT NULL CHECK (operation IN ('INSERT', 'UPDATE', 'DELETE')),
    payload       JSONB NOT NULL,
    applied_nodes TEXT[] NOT NULL DEFAULT '{}',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
