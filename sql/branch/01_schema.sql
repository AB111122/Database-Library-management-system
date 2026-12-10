-- Branch Node ({NODE_NAME}, branch_id = {BRANCH_ID}) Schema
-- Replicated master tables (read-only via logical replication from HQ),
-- horizontally fragmented local tables with strict CHECK constraints,
-- collision-free per-branch BIGINT ID sequences, and local audit log.

CREATE EXTENSION IF NOT EXISTS postgres_fdw;

-- ============================================================================
-- 1. Replicated Tables (Subscribed from HQ, Read-Only on Branch Nodes)
-- ============================================================================

CREATE TABLE IF NOT EXISTS branches (
    branch_id   INT PRIMARY KEY,
    branch_name VARCHAR(120) NOT NULL,
    city        VARCHAR(80) NOT NULL,
    address     TEXT NOT NULL,
    phone       VARCHAR(30) NOT NULL
);

CREATE TABLE IF NOT EXISTS book_catalog (
    isbn         VARCHAR(20) PRIMARY KEY,
    title        VARCHAR(255) NOT NULL,
    author       VARCHAR(180) NOT NULL,
    category     VARCHAR(80) NOT NULL,
    publisher    VARCHAR(120) NOT NULL,
    publish_year INT NOT NULL CHECK (publish_year BETWEEN 1450 AND 2100)
);

CREATE INDEX IF NOT EXISTS idx_branch_book_catalog_category ON book_catalog (category);
CREATE INDEX IF NOT EXISTS idx_branch_book_catalog_title ON book_catalog (title);

-- Read-only guard trigger:
-- Fires on normal client sessions (session_replication_role = 'origin'),
-- while PostgreSQL logical replication apply workers run in 'replica' role
-- and replicate changes from HQ cleanly.
CREATE OR REPLACE FUNCTION enforce_readonly_replicated()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Replicated table "%" is READ-ONLY on branch node "{NODE_NAME}". Perform writes on HQ (hq_db).', TG_TABLE_NAME
        USING ERRCODE = '42501';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_readonly_branches ON branches;
CREATE TRIGGER trg_readonly_branches
    BEFORE INSERT OR UPDATE OR DELETE ON branches
    FOR EACH STATEMENT
    EXECUTE FUNCTION enforce_readonly_replicated();

DROP TRIGGER IF EXISTS trg_readonly_book_catalog ON book_catalog;
CREATE TRIGGER trg_readonly_book_catalog
    BEFORE INSERT OR UPDATE OR DELETE ON book_catalog
    FOR EACH STATEMENT
    EXECUTE FUNCTION enforce_readonly_replicated();

-- ============================================================================
-- 2. Per-Node Collision-Free Sequences: ID = ({BRANCH_ID} * 1000000 + seq)
-- ============================================================================

CREATE SEQUENCE IF NOT EXISTS book_copies_seq START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS member_core_seq START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS borrowings_seq  START WITH 1 INCREMENT BY 1;

-- ============================================================================
-- 3. Horizontally Fragmented Tables (Allocated by branch_id = {BRANCH_ID})
-- ============================================================================

CREATE TABLE IF NOT EXISTS book_copies (
    copy_id        BIGINT PRIMARY KEY DEFAULT ({BRANCH_ID} * 1000000 + nextval('book_copies_seq')),
    isbn           VARCHAR(20) NOT NULL REFERENCES book_catalog(isbn) ON UPDATE CASCADE ON DELETE RESTRICT,
    branch_id      INT NOT NULL DEFAULT {BRANCH_ID} REFERENCES branches(branch_id),
    status         VARCHAR(20) NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'borrowed', 'lost')),
    shelf_location VARCHAR(40) NOT NULL,
    CONSTRAINT chk_book_copies_fragment_branch CHECK (branch_id = {BRANCH_ID})
);

CREATE INDEX IF NOT EXISTS idx_book_copies_isbn ON book_copies (isbn);
CREATE INDEX IF NOT EXISTS idx_book_copies_status ON book_copies (status);

-- Vertical Fragment #1 (Core Member Profile) + Horizontal Fragment by home_branch_id
CREATE TABLE IF NOT EXISTS member_core (
    member_id         BIGINT PRIMARY KEY DEFAULT ({BRANCH_ID} * 1000000 + nextval('member_core_seq')),
    full_name         VARCHAR(150) NOT NULL,
    home_branch_id    INT NOT NULL DEFAULT {BRANCH_ID} REFERENCES branches(branch_id),
    membership_status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (membership_status IN ('active', 'suspended', 'expired')),
    joined_date       DATE NOT NULL DEFAULT CURRENT_DATE,
    CONSTRAINT chk_member_core_fragment_branch CHECK (home_branch_id = {BRANCH_ID})
);

CREATE INDEX IF NOT EXISTS idx_member_core_name ON member_core (full_name);

-- Horizontal Fragment: Borrowings stored at the branch that owns the COPY (copy_branch_id)
CREATE TABLE IF NOT EXISTS borrowings (
    borrow_id        BIGINT PRIMARY KEY DEFAULT ({BRANCH_ID} * 1000000 + nextval('borrowings_seq')),
    copy_id          BIGINT NOT NULL REFERENCES book_copies(copy_id),
    member_id        BIGINT NOT NULL,
    member_branch_id INT NOT NULL REFERENCES branches(branch_id),
    copy_branch_id   INT NOT NULL DEFAULT {BRANCH_ID} REFERENCES branches(branch_id),
    borrow_date      DATE NOT NULL DEFAULT CURRENT_DATE,
    due_date         DATE NOT NULL,
    return_date      DATE NULL,
    fine_amount      NUMERIC(10, 2) NOT NULL DEFAULT 0 CHECK (fine_amount >= 0),
    status           VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'returned', 'overdue')),
    CONSTRAINT chk_borrowings_fragment_copy_branch CHECK (copy_branch_id = {BRANCH_ID})
);

CREATE INDEX IF NOT EXISTS idx_borrowings_copy_id ON borrowings (copy_id);
CREATE INDEX IF NOT EXISTS idx_borrowings_member_id ON borrowings (member_id);
CREATE INDEX IF NOT EXISTS idx_borrowings_status ON borrowings (status);

-- ============================================================================
-- 4. Node Audit Log
-- ============================================================================

CREATE TABLE IF NOT EXISTS audit_log (
    id         BIGSERIAL PRIMARY KEY,
    node       VARCHAR(20) NOT NULL DEFAULT '{NODE_NAME}',
    action     VARCHAR(80) NOT NULL,
    details    TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_branch_audit_created_at ON audit_log (created_at DESC);
