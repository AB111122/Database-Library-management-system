-- HQ Node (hq_db) Fragmentation & Allocation Catalog Seed
-- Describes the exact distribution schema of the library network for the DBA Console.

INSERT INTO fragment_map (fragment_name, table_name, fragment_type, predicate_or_columns, allocated_node, description)
VALUES
    -- Replicated Global Tables
    ('branches_hq', 'branches', 'replicated', 'ALL ROWS (Publisher / Master)', 'hq_db',
     'Master branch directory owned by HQ and published via logical replication (hq_catalog_pub).'),
    ('branches_khi', 'branches', 'replicated', 'ALL ROWS (Read-Only Replica)', 'khi_db',
     'Read-only logical replica of branches at Karachi branch node.'),
    ('branches_lhr', 'branches', 'replicated', 'ALL ROWS (Read-Only Replica)', 'lhr_db',
     'Read-only logical replica of branches at Lahore branch node.'),
    ('branches_isb', 'branches', 'replicated', 'ALL ROWS (Read-Only Replica)', 'isb_db',
     'Read-only logical replica of branches at Islamabad branch node.'),

    ('book_catalog_hq', 'book_catalog', 'replicated', 'ALL ROWS (Publisher / Master)', 'hq_db',
     'Master global book catalog owned by HQ and published via logical replication (hq_catalog_pub).'),
    ('book_catalog_khi', 'book_catalog', 'replicated', 'ALL ROWS (Read-Only Replica)', 'khi_db',
     'Read-only logical replica of book_catalog at Karachi branch node.'),
    ('book_catalog_lhr', 'book_catalog', 'replicated', 'ALL ROWS (Read-Only Replica)', 'lhr_db',
     'Read-only logical replica of book_catalog at Lahore branch node.'),
    ('book_catalog_isb', 'book_catalog', 'replicated', 'ALL ROWS (Read-Only Replica)', 'isb_db',
     'Read-only logical replica of book_catalog at Islamabad branch node.'),

    -- Vertical Fragment #2 (Private Member PII)
    ('member_private_hq', 'member_private', 'vertical', 'COLUMNS (member_id, email, phone, address, cnic)', 'hq_db',
     'Vertical fragment #2 storing sensitive member PII exclusively on HQ for centralized privacy control.'),

    -- Horizontal + Vertical Fragment #1 (Member Core)
    ('member_core_khi', 'member_core', 'horizontal', 'home_branch_id = 1 | COLS (member_id, full_name, home_branch_id, membership_status, joined_date)', 'khi_db',
     'Karachi horizontal fragment of vertical fragment #1 (core member profile). Enforced by CHECK (home_branch_id = 1).'),
    ('member_core_lhr', 'member_core', 'horizontal', 'home_branch_id = 2 | COLS (member_id, full_name, home_branch_id, membership_status, joined_date)', 'lhr_db',
     'Lahore horizontal fragment of vertical fragment #1 (core member profile). Enforced by CHECK (home_branch_id = 2).'),
    ('member_core_isb', 'member_core', 'horizontal', 'home_branch_id = 3 | COLS (member_id, full_name, home_branch_id, membership_status, joined_date)', 'isb_db',
     'Islamabad horizontal fragment of vertical fragment #1 (core member profile). Enforced by CHECK (home_branch_id = 3).'),

    -- Horizontal Fragments (Book Copies)
    ('book_copies_khi', 'book_copies', 'horizontal', 'branch_id = 1', 'khi_db',
     'Physical book copies located at Karachi Central Library. Enforced by CHECK (branch_id = 1).'),
    ('book_copies_lhr', 'book_copies', 'horizontal', 'branch_id = 2', 'lhr_db',
     'Physical book copies located at Lahore Main Library. Enforced by CHECK (branch_id = 2).'),
    ('book_copies_isb', 'book_copies', 'horizontal', 'branch_id = 3', 'isb_db',
     'Physical book copies located at Islamabad National Library. Enforced by CHECK (branch_id = 3).'),

    -- Horizontal Fragments (Borrowings allocated by copy_branch_id)
    ('borrowings_khi', 'borrowings', 'horizontal', 'copy_branch_id = 1', 'khi_db',
     'Borrowing transactions for copies owned by Karachi branch. Enforced by CHECK (copy_branch_id = 1).'),
    ('borrowings_lhr', 'borrowings', 'horizontal', 'copy_branch_id = 2', 'lhr_db',
     'Borrowing transactions for copies owned by Lahore branch. Enforced by CHECK (copy_branch_id = 2).'),
    ('borrowings_isb', 'borrowings', 'horizontal', 'copy_branch_id = 3', 'isb_db',
     'Borrowing transactions for copies owned by Islamabad branch. Enforced by CHECK (copy_branch_id = 3).')
ON CONFLICT (fragment_name) DO UPDATE SET
    table_name           = EXCLUDED.table_name,
    fragment_type        = EXCLUDED.fragment_type,
    predicate_or_columns = EXCLUDED.predicate_or_columns,
    allocated_node       = EXCLUDED.allocated_node,
    description          = EXCLUDED.description;
