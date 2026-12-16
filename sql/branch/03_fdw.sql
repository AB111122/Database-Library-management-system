-- Branch Node ({NODE_NAME}) Foreign Data Wrapper Configuration
-- Connects this branch node to HQ (member_private) and peer branches (book_copies, member_core)
-- to enable member reconstruction and cross-branch availability searches directly from any branch.

CREATE EXTENSION IF NOT EXISTS postgres_fdw;

-- Foreign Server: HQ
CREATE SERVER IF NOT EXISTS hq_srv
    FOREIGN DATA WRAPPER postgres_fdw
    OPTIONS (host '{HQ_HOST}', port '{HQ_PORT}', dbname 'dlms');

CREATE USER MAPPING IF NOT EXISTS FOR postgres
    SERVER hq_srv
    OPTIONS (user 'postgres', password 'postgres');

-- Foreign Server: Peer 1 ({PEER1_NODE})
CREATE SERVER IF NOT EXISTS {PEER1_PREFIX}_srv
    FOREIGN DATA WRAPPER postgres_fdw
    OPTIONS (host '{PEER1_HOST}', port '{PEER1_PORT}', dbname 'dlms');

CREATE USER MAPPING IF NOT EXISTS FOR postgres
    SERVER {PEER1_PREFIX}_srv
    OPTIONS (user 'postgres', password 'postgres');

-- Foreign Server: Peer 2 ({PEER2_NODE})
CREATE SERVER IF NOT EXISTS {PEER2_PREFIX}_srv
    FOREIGN DATA WRAPPER postgres_fdw
    OPTIONS (host '{PEER2_HOST}', port '{PEER2_PORT}', dbname 'dlms');

CREATE USER MAPPING IF NOT EXISTS FOR postgres
    SERVER {PEER2_PREFIX}_srv
    OPTIONS (user 'postgres', password 'postgres');

-- Foreign Table: HQ Vertical Fragment #2 (member_private)
CREATE FOREIGN TABLE IF NOT EXISTS hq_member_private (
    member_id BIGINT,
    email     VARCHAR(150),
    phone     VARCHAR(30),
    address   TEXT,
    cnic      VARCHAR(20)
) SERVER hq_srv OPTIONS (schema_name 'public', table_name 'member_private');

-- Foreign Tables: Peer Branch Book Copies
CREATE FOREIGN TABLE IF NOT EXISTS {PEER1_PREFIX}_book_copies (
    copy_id        BIGINT,
    isbn           VARCHAR(20),
    branch_id      INT,
    status         VARCHAR(20),
    shelf_location VARCHAR(40)
) SERVER {PEER1_PREFIX}_srv OPTIONS (schema_name 'public', table_name 'book_copies');

CREATE FOREIGN TABLE IF NOT EXISTS {PEER2_PREFIX}_book_copies (
    copy_id        BIGINT,
    isbn           VARCHAR(20),
    branch_id      INT,
    status         VARCHAR(20),
    shelf_location VARCHAR(40)
) SERVER {PEER2_PREFIX}_srv OPTIONS (schema_name 'public', table_name 'book_copies');

-- Foreign Tables: Peer Branch Member Core
CREATE FOREIGN TABLE IF NOT EXISTS {PEER1_PREFIX}_member_core (
    member_id         BIGINT,
    full_name         VARCHAR(150),
    home_branch_id    INT,
    membership_status VARCHAR(20),
    joined_date       DATE
) SERVER {PEER1_PREFIX}_srv OPTIONS (schema_name 'public', table_name 'member_core');

CREATE FOREIGN TABLE IF NOT EXISTS {PEER2_PREFIX}_member_core (
    member_id         BIGINT,
    full_name         VARCHAR(150),
    home_branch_id    INT,
    membership_status VARCHAR(20),
    joined_date       DATE
) SERVER {PEER2_PREFIX}_srv OPTIONS (schema_name 'public', table_name 'member_core');

-- Local Member Reconstruction View (Vertical Join: local member_core + remote hq_member_private)
CREATE OR REPLACE VIEW v_branch_members_full AS
SELECT
    mc.member_id,
    mc.full_name,
    mc.home_branch_id,
    mc.membership_status,
    mc.joined_date,
    mp.email,
    mp.phone,
    mp.address,
    mp.cnic,
    '{NODE_NAME}'::TEXT AS core_node,
    'hq_db'::TEXT AS private_node
FROM member_core mc
JOIN hq_member_private mp ON mp.member_id = mc.member_id;

-- Cross-Branch Network Availability View (Executed from this branch via FDW)
CREATE OR REPLACE VIEW v_network_book_copies AS
SELECT copy_id, isbn, branch_id, status, shelf_location, '{NODE_NAME}'::TEXT AS source_node FROM book_copies
UNION ALL
SELECT copy_id, isbn, branch_id, status, shelf_location, '{PEER1_NODE}'::TEXT AS source_node FROM {PEER1_PREFIX}_book_copies
UNION ALL
SELECT copy_id, isbn, branch_id, status, shelf_location, '{PEER2_NODE}'::TEXT AS source_node FROM {PEER2_PREFIX}_book_copies;
