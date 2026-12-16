-- HQ Node (hq_db) Foreign Data Wrapper Configuration
-- Connects HQ to Karachi (khi_db), Lahore (lhr_db), and Islamabad (isb_db)
-- to query horizontal fragments across the distributed network.

CREATE EXTENSION IF NOT EXISTS postgres_fdw;

-- Foreign Servers
CREATE SERVER IF NOT EXISTS khi_srv
    FOREIGN DATA WRAPPER postgres_fdw
    OPTIONS (host '{KHI_HOST}', port '{KHI_PORT}', dbname 'dlms');

CREATE SERVER IF NOT EXISTS lhr_srv
    FOREIGN DATA WRAPPER postgres_fdw
    OPTIONS (host '{LHR_HOST}', port '{LHR_PORT}', dbname 'dlms');

CREATE SERVER IF NOT EXISTS isb_srv
    FOREIGN DATA WRAPPER postgres_fdw
    OPTIONS (host '{ISB_HOST}', port '{ISB_PORT}', dbname 'dlms');

-- User Mappings
CREATE USER MAPPING IF NOT EXISTS FOR postgres
    SERVER khi_srv
    OPTIONS (user 'postgres', password 'postgres');

CREATE USER MAPPING IF NOT EXISTS FOR postgres
    SERVER lhr_srv
    OPTIONS (user 'postgres', password 'postgres');

CREATE USER MAPPING IF NOT EXISTS FOR postgres
    SERVER isb_srv
    OPTIONS (user 'postgres', password 'postgres');

-- Foreign Tables: Karachi (khi_db, branch_id = 1)
CREATE FOREIGN TABLE IF NOT EXISTS khi_book_copies (
    copy_id        BIGINT,
    isbn           VARCHAR(20),
    branch_id      INT,
    status         VARCHAR(20),
    shelf_location VARCHAR(40)
) SERVER khi_srv OPTIONS (schema_name 'public', table_name 'book_copies');

CREATE FOREIGN TABLE IF NOT EXISTS khi_member_core (
    member_id         BIGINT,
    full_name         VARCHAR(150),
    home_branch_id    INT,
    membership_status VARCHAR(20),
    joined_date       DATE
) SERVER khi_srv OPTIONS (schema_name 'public', table_name 'member_core');

CREATE FOREIGN TABLE IF NOT EXISTS khi_borrowings (
    borrow_id        BIGINT,
    copy_id          BIGINT,
    member_id        BIGINT,
    member_branch_id INT,
    copy_branch_id   INT,
    borrow_date      DATE,
    due_date         DATE,
    return_date      DATE,
    fine_amount      NUMERIC(10, 2),
    status           VARCHAR(20)
) SERVER khi_srv OPTIONS (schema_name 'public', table_name 'borrowings');

CREATE FOREIGN TABLE IF NOT EXISTS khi_audit_log (
    id         BIGINT,
    node       VARCHAR(20),
    action     VARCHAR(80),
    details    TEXT,
    created_at TIMESTAMPTZ
) SERVER khi_srv OPTIONS (schema_name 'public', table_name 'audit_log');

-- Foreign Tables: Lahore (lhr_db, branch_id = 2)
CREATE FOREIGN TABLE IF NOT EXISTS lhr_book_copies (
    copy_id        BIGINT,
    isbn           VARCHAR(20),
    branch_id      INT,
    status         VARCHAR(20),
    shelf_location VARCHAR(40)
) SERVER lhr_srv OPTIONS (schema_name 'public', table_name 'book_copies');

CREATE FOREIGN TABLE IF NOT EXISTS lhr_member_core (
    member_id         BIGINT,
    full_name         VARCHAR(150),
    home_branch_id    INT,
    membership_status VARCHAR(20),
    joined_date       DATE
) SERVER lhr_srv OPTIONS (schema_name 'public', table_name 'member_core');

CREATE FOREIGN TABLE IF NOT EXISTS lhr_borrowings (
    borrow_id        BIGINT,
    copy_id          BIGINT,
    member_id        BIGINT,
    member_branch_id INT,
    copy_branch_id   INT,
    borrow_date      DATE,
    due_date         DATE,
    return_date      DATE,
    fine_amount      NUMERIC(10, 2),
    status           VARCHAR(20)
) SERVER lhr_srv OPTIONS (schema_name 'public', table_name 'borrowings');

CREATE FOREIGN TABLE IF NOT EXISTS lhr_audit_log (
    id         BIGINT,
    node       VARCHAR(20),
    action     VARCHAR(80),
    details    TEXT,
    created_at TIMESTAMPTZ
) SERVER lhr_srv OPTIONS (schema_name 'public', table_name 'audit_log');

-- Foreign Tables: Islamabad (isb_db, branch_id = 3)
CREATE FOREIGN TABLE IF NOT EXISTS isb_book_copies (
    copy_id        BIGINT,
    isbn           VARCHAR(20),
    branch_id      INT,
    status         VARCHAR(20),
    shelf_location VARCHAR(40)
) SERVER isb_srv OPTIONS (schema_name 'public', table_name 'book_copies');

CREATE FOREIGN TABLE IF NOT EXISTS isb_member_core (
    member_id         BIGINT,
    full_name         VARCHAR(150),
    home_branch_id    INT,
    membership_status VARCHAR(20),
    joined_date       DATE
) SERVER isb_srv OPTIONS (schema_name 'public', table_name 'member_core');

CREATE FOREIGN TABLE IF NOT EXISTS isb_borrowings (
    borrow_id        BIGINT,
    copy_id          BIGINT,
    member_id        BIGINT,
    member_branch_id INT,
    copy_branch_id   INT,
    borrow_date      DATE,
    due_date         DATE,
    return_date      DATE,
    fine_amount      NUMERIC(10, 2),
    status           VARCHAR(20)
) SERVER isb_srv OPTIONS (schema_name 'public', table_name 'borrowings');

CREATE FOREIGN TABLE IF NOT EXISTS isb_audit_log (
    id         BIGINT,
    node       VARCHAR(20),
    action     VARCHAR(80),
    details    TEXT,
    created_at TIMESTAMPTZ
) SERVER isb_srv OPTIONS (schema_name 'public', table_name 'audit_log');
