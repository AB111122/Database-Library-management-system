-- HQ Node (hq_db) Global Reconstructed Views & Centralized Reporting Views
-- Combines horizontal fragments via UNION ALL and vertical fragments via JOIN.

-- ============================================================================
-- 1. Global Fragment Reconstruction Views
-- ============================================================================

CREATE OR REPLACE VIEW all_book_copies AS
SELECT copy_id, isbn, branch_id, status, shelf_location, 'khi_db'::TEXT AS source_node FROM khi_book_copies
UNION ALL
SELECT copy_id, isbn, branch_id, status, shelf_location, 'lhr_db'::TEXT AS source_node FROM lhr_book_copies
UNION ALL
SELECT copy_id, isbn, branch_id, status, shelf_location, 'isb_db'::TEXT AS source_node FROM isb_book_copies;

CREATE OR REPLACE VIEW all_member_core AS
SELECT member_id, full_name, home_branch_id, membership_status, joined_date, 'khi_db'::TEXT AS core_node FROM khi_member_core
UNION ALL
SELECT member_id, full_name, home_branch_id, membership_status, joined_date, 'lhr_db'::TEXT AS core_node FROM lhr_member_core
UNION ALL
SELECT member_id, full_name, home_branch_id, membership_status, joined_date, 'isb_db'::TEXT AS core_node FROM isb_member_core;

-- Reconstruct full member record from horizontal branch fragment + HQ vertical fragment
CREATE OR REPLACE VIEW all_members AS
SELECT
    mc.member_id,
    mc.full_name,
    mc.home_branch_id,
    b.branch_name,
    b.city AS branch_city,
    mc.membership_status,
    mc.joined_date,
    mp.email,
    mp.phone,
    mp.address,
    mp.cnic,
    mc.core_node,
    'hq_db'::TEXT AS private_node
FROM all_member_core mc
JOIN member_private mp ON mp.member_id = mc.member_id
JOIN branches b ON b.branch_id = mc.home_branch_id;

CREATE OR REPLACE VIEW all_borrowings AS
SELECT borrow_id, copy_id, member_id, member_branch_id, copy_branch_id,
       borrow_date, due_date, return_date, fine_amount, status, 'khi_db'::TEXT AS source_node
FROM khi_borrowings
UNION ALL
SELECT borrow_id, copy_id, member_id, member_branch_id, copy_branch_id,
       borrow_date, due_date, return_date, fine_amount, status, 'lhr_db'::TEXT AS source_node
FROM lhr_borrowings
UNION ALL
SELECT borrow_id, copy_id, member_id, member_branch_id, copy_branch_id,
       borrow_date, due_date, return_date, fine_amount, status, 'isb_db'::TEXT AS source_node
FROM isb_borrowings;

CREATE OR REPLACE VIEW all_audit_log AS
SELECT id, node, action, details, created_at FROM audit_log
UNION ALL
SELECT id, node, action, details, created_at FROM khi_audit_log
UNION ALL
SELECT id, node, action, details, created_at FROM lhr_audit_log
UNION ALL
SELECT id, node, action, details, created_at FROM isb_audit_log;

-- ============================================================================
-- 2. Six Centralized Reporting Views
-- ============================================================================

-- Report 1: Books and copies per branch with availability counts
CREATE OR REPLACE VIEW rpt_branch_inventory AS
SELECT
    b.branch_id,
    b.branch_name,
    b.city,
    COUNT(DISTINCT c.isbn) AS distinct_titles,
    COUNT(c.copy_id) AS total_copies,
    COUNT(c.copy_id) FILTER (WHERE c.status = 'available') AS available_copies,
    COUNT(c.copy_id) FILTER (WHERE c.status = 'borrowed') AS borrowed_copies,
    COUNT(c.copy_id) FILTER (WHERE c.status = 'lost') AS lost_copies,
    ROUND(
        CASE WHEN COUNT(c.copy_id) = 0 THEN 0
             ELSE (COUNT(c.copy_id) FILTER (WHERE c.status = 'borrowed'))::NUMERIC * 100.0 / COUNT(c.copy_id)
        END, 1
    ) AS utilization_pct
FROM branches b
LEFT JOIN all_book_copies c ON c.branch_id = b.branch_id
GROUP BY b.branch_id, b.branch_name, b.city
ORDER BY b.branch_id;

-- Report 2: Active borrowings across all branches
CREATE OR REPLACE VIEW rpt_active_borrowings AS
SELECT
    br.borrow_id,
    br.copy_id,
    bc.isbn,
    bc.title,
    bc.author,
    br.member_id,
    mc.full_name AS member_name,
    br.member_branch_id,
    mb.branch_name AS member_branch_name,
    br.copy_branch_id,
    cb.branch_name AS copy_branch_name,
    (br.member_branch_id <> br.copy_branch_id) AS is_cross_branch,
    br.borrow_date,
    br.due_date,
    GREATEST(0, (CURRENT_DATE - br.due_date))::INT AS days_overdue,
    (GREATEST(0, (CURRENT_DATE - br.due_date)) * 10)::NUMERIC(10, 2) AS accrued_fine,
    CASE
        WHEN br.due_date < CURRENT_DATE THEN 'overdue'
        ELSE br.status
    END AS effective_status,
    br.source_node
FROM all_borrowings br
JOIN all_book_copies c ON c.copy_id = br.copy_id
JOIN book_catalog bc ON bc.isbn = c.isbn
JOIN all_member_core mc ON mc.member_id = br.member_id
JOIN branches mb ON mb.branch_id = br.member_branch_id
JOIN branches cb ON cb.branch_id = br.copy_branch_id
WHERE br.return_date IS NULL
ORDER BY br.due_date ASC, br.borrow_id ASC;

-- Report 3: Overdue borrowings and calculated fines (Rs 10 per day)
CREATE OR REPLACE VIEW rpt_overdue_fines AS
SELECT
    br.borrow_id,
    br.copy_id,
    bc.isbn,
    bc.title,
    br.member_id,
    m.full_name AS member_name,
    m.email AS member_email,
    m.phone AS member_phone,
    mb.branch_name AS member_branch_name,
    cb.branch_name AS copy_branch_name,
    (br.member_branch_id <> br.copy_branch_id) AS is_cross_branch,
    br.borrow_date,
    br.due_date,
    br.return_date,
    GREATEST(0, (COALESCE(br.return_date, CURRENT_DATE) - br.due_date))::INT AS days_overdue,
    (GREATEST(0, (COALESCE(br.return_date, CURRENT_DATE) - br.due_date)) * 10)::NUMERIC(10, 2) AS calculated_fine_rs,
    br.fine_amount AS recorded_fine_rs,
    CASE
        WHEN br.return_date IS NULL THEN 'overdue'
        ELSE 'returned_late'
    END AS loan_state
FROM all_borrowings br
JOIN all_book_copies c ON c.copy_id = br.copy_id
JOIN book_catalog bc ON bc.isbn = c.isbn
JOIN all_members m ON m.member_id = br.member_id
JOIN branches mb ON mb.branch_id = br.member_branch_id
JOIN branches cb ON cb.branch_id = br.copy_branch_id
WHERE (br.return_date IS NULL AND br.due_date < CURRENT_DATE)
   OR (br.return_date IS NOT NULL AND br.return_date > br.due_date)
ORDER BY calculated_fine_rs DESC, br.due_date ASC;

-- Report 4: Most borrowed books overall
CREATE OR REPLACE VIEW rpt_most_borrowed_books AS
WITH copy_stats AS (
    SELECT
        isbn,
        COUNT(*) AS total_copies,
        COUNT(*) FILTER (WHERE status = 'available') AS available_copies
    FROM all_book_copies
    GROUP BY isbn
),
borrow_stats AS (
    SELECT
        c.isbn,
        COUNT(br.borrow_id) AS total_borrows,
        COUNT(br.borrow_id) FILTER (WHERE br.return_date IS NULL) AS active_borrows,
        COUNT(br.borrow_id) FILTER (WHERE br.member_branch_id <> br.copy_branch_id) AS cross_branch_borrows
    FROM all_borrowings br
    JOIN all_book_copies c ON c.copy_id = br.copy_id
    GROUP BY c.isbn
)
SELECT
    bc.isbn,
    bc.title,
    bc.author,
    bc.category,
    bc.publish_year,
    COALESCE(bs.total_borrows, 0) AS total_borrows,
    COALESCE(bs.active_borrows, 0) AS active_borrows,
    COALESCE(bs.cross_branch_borrows, 0) AS cross_branch_borrows,
    COALESCE(cs.total_copies, 0) AS total_copies,
    COALESCE(cs.available_copies, 0) AS available_copies
FROM book_catalog bc
LEFT JOIN borrow_stats bs ON bs.isbn = bc.isbn
LEFT JOIN copy_stats cs ON cs.isbn = bc.isbn
ORDER BY total_borrows DESC, bc.title ASC;

-- Report 5: Members per branch and top borrowers
CREATE OR REPLACE VIEW rpt_members_top_borrowers AS
WITH branch_counts AS (
    SELECT home_branch_id, COUNT(*) AS branch_member_count
    FROM all_member_core
    GROUP BY home_branch_id
),
member_loans AS (
    SELECT
        member_id,
        COUNT(*) AS total_borrows,
        COUNT(*) FILTER (WHERE return_date IS NULL) AS active_borrows,
        COUNT(*) FILTER (WHERE member_branch_id <> copy_branch_id) AS cross_branch_borrows,
        COALESCE(SUM(
            CASE
                WHEN return_date IS NULL AND due_date < CURRENT_DATE
                    THEN (CURRENT_DATE - due_date) * 10
                ELSE fine_amount
            END
        ), 0)::NUMERIC(10, 2) AS total_fines_rs
    FROM all_borrowings
    GROUP BY member_id
)
SELECT
    m.member_id,
    m.full_name,
    m.email,
    m.home_branch_id,
    m.branch_name,
    m.membership_status,
    bc.branch_member_count,
    COALESCE(ml.total_borrows, 0) AS total_borrows,
    COALESCE(ml.active_borrows, 0) AS active_borrows,
    COALESCE(ml.cross_branch_borrows, 0) AS cross_branch_borrows,
    COALESCE(ml.total_fines_rs, 0)::NUMERIC(10, 2) AS total_fines_rs
FROM all_members m
JOIN branch_counts bc ON bc.home_branch_id = m.home_branch_id
LEFT JOIN member_loans ml ON ml.member_id = m.member_id
ORDER BY total_borrows DESC, m.member_id ASC;

-- Report 6: Cross-branch borrowing activity (member_branch_id <> copy_branch_id)
CREATE OR REPLACE VIEW rpt_cross_branch_activity AS
SELECT
    br.borrow_id,
    br.copy_id,
    bc.isbn,
    bc.title,
    br.member_id,
    mc.full_name AS member_name,
    br.member_branch_id,
    mb.branch_name AS member_branch_name,
    br.copy_branch_id,
    cb.branch_name AS copy_branch_name,
    br.borrow_date,
    br.due_date,
    br.return_date,
    CASE
        WHEN br.return_date IS NULL AND br.due_date < CURRENT_DATE
            THEN ((CURRENT_DATE - br.due_date) * 10)::NUMERIC(10, 2)
        ELSE br.fine_amount
    END AS fine_rs,
    CASE
        WHEN br.return_date IS NULL AND br.due_date < CURRENT_DATE THEN 'overdue'
        ELSE br.status
    END AS effective_status,
    br.source_node AS stored_on_node
FROM all_borrowings br
JOIN all_book_copies c ON c.copy_id = br.copy_id
JOIN book_catalog bc ON bc.isbn = c.isbn
JOIN all_member_core mc ON mc.member_id = br.member_id
JOIN branches mb ON mb.branch_id = br.member_branch_id
JOIN branches cb ON cb.branch_id = br.copy_branch_id
WHERE br.member_branch_id <> br.copy_branch_id
ORDER BY br.borrow_date DESC, br.borrow_id DESC;
