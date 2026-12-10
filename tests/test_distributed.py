"""Comprehensive pytest suite for the Distributed Library Management System.

Tests:
  1. Horizontal fragmentation CHECK constraints & read-only replicated table guards
  2. Native PostgreSQL logical replication propagation (INSERT / UPDATE / DELETE)
  3. Vertical + horizontal member fragmentation & reconstruction
  4. Cross-branch 2PC borrow & return commit
  5. Cross-branch 2PC rollback under Simulate-Failure mode
  6. Concurrent double-borrow prevention via SELECT ... FOR UPDATE
  7. Centralized FDW reports & EXPLAIN (VERBOSE) Foreign Scan verification
  8. Cross-branch availability search executed directly on a branch node
  9. Prepared transaction inspection & DBA manual resolution (pg_prepared_xacts)
 10. Full 10-point Consistency Checker (PASS)
 11. All HTML pages render with HTTP 200
"""

import threading
import time
import uuid

import psycopg2
import pytest

from app import app
from db import ALL_NODES, BRANCH_NODES, get_raw_conn, query_one


@pytest.fixture(scope="module")
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def _wait_for(predicate, timeout=10.0, interval=0.2):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


# ============================================================================
# 1. Fragmentation CHECK Constraints & Read-Only Replicated Table Enforcement
# ============================================================================

def test_fragmentation_check_constraints():
    """Each branch node must reject rows belonging to another branch_id via CHECK constraints."""
    # Wrong branch_id in khi_db.book_copies (expects branch_id = 1)
    conn = get_raw_conn("khi_db", autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT isbn FROM book_catalog LIMIT 1")
            isbn = cur.fetchone()[0]
            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute(
                    "INSERT INTO book_copies (isbn, branch_id, status, shelf_location) VALUES (%s, 2, 'available', 'BAD-1')",
                    (isbn,),
                )
        conn.rollback()
    finally:
        conn.close()

    # Wrong home_branch_id in lhr_db.member_core (expects home_branch_id = 2)
    conn = get_raw_conn("lhr_db", autocommit=False)
    try:
        with conn.cursor() as cur:
            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute(
                    "INSERT INTO member_core (full_name, home_branch_id, membership_status) VALUES ('Wrong Branch User', 3, 'active')"
                )
        conn.rollback()
    finally:
        conn.close()

    # Wrong copy_branch_id in isb_db.borrowings (expects copy_branch_id = 3)
    conn = get_raw_conn("isb_db", autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT copy_id FROM book_copies LIMIT 1")
            copy_id = cur.fetchone()[0]
            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute(
                    """
                    INSERT INTO borrowings (copy_id, member_id, member_branch_id, copy_branch_id, due_date)
                    VALUES (%s, 1000001, 1, 1, CURRENT_DATE + 14)
                    """,
                    (copy_id,),
                )
        conn.rollback()
    finally:
        conn.close()


def test_replicated_tables_readonly_on_branches():
    """Direct client writes to replicated book_catalog on a branch node must be rejected."""
    conn = get_raw_conn("khi_db", autocommit=False)
    try:
        with conn.cursor() as cur:
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                cur.execute(
                    """
                    INSERT INTO book_catalog (isbn, title, author, category, publisher, publish_year)
                    VALUES ('978-0-00-000000-0', 'Illegal Branch Write', 'Nobody', 'Test', 'None', 2025)
                    """
                )
        conn.rollback()
    finally:
        conn.close()


# ============================================================================
# 2. Logical Replication Propagation (HQ -> KHI, LHR, ISB)
# ============================================================================

def test_logical_replication_propagation(client):
    """Adding, updating, and deleting a book on HQ must automatically propagate to all 3 branches."""
    isbn = f"978-9-88-{uuid.uuid4().hex[:6]}-1"

    # Create on HQ
    resp = client.post(
        "/api/books",
        json={
            "isbn": isbn,
            "title": "Pytest Replication Verification",
            "author": "Distributed Test Bot",
            "category": "Databases",
            "publisher": "Test Press",
            "publish_year": 2025,
        },
    )
    assert resp.status_code == 201, resp.get_json()

    # Wait for logical replication to deliver to all 3 branches
    synced = _wait_for(
        lambda: all(
            query_one(node, "SELECT title FROM book_catalog WHERE isbn = %s", (isbn,)) is not None
            for node in BRANCH_NODES
        ),
        timeout=10.0,
    )
    assert synced, "New HQ book did not replicate to all 3 branch nodes in time!"

    # Update on HQ -> verify propagation
    upd = client.put(f"/api/books/{isbn}", json={"title": "Pytest Replication Updated"})
    assert upd.status_code == 200
    updated_synced = _wait_for(
        lambda: all(
            (query_one(node, "SELECT title FROM book_catalog WHERE isbn = %s", (isbn,)) or {}).get("title")
            == "Pytest Replication Updated"
            for node in BRANCH_NODES
        ),
        timeout=10.0,
    )
    assert updated_synced, "HQ book update did not replicate to all 3 branches!"

    # Delete on HQ -> verify deletion propagates cleanly
    dele = client.delete(f"/api/books/{isbn}")
    assert dele.status_code == 200
    deleted_synced = _wait_for(
        lambda: all(
            query_one(node, "SELECT 1 FROM book_catalog WHERE isbn = %s", (isbn,)) is None
            for node in BRANCH_NODES
        ),
        timeout=10.0,
    )
    assert deleted_synced, "HQ book delete did not replicate to all 3 branches!"


# ============================================================================
# 3. Vertical + Horizontal Member Fragmentation & Isolation
# ============================================================================

def test_member_vertical_and_horizontal_fragmentation(client):
    """A member registered at Karachi exists ONLY in khi_db.member_core and hq_db.member_private."""
    tag = uuid.uuid4().hex[:8]
    resp = client.post(
        "/api/members",
        json={
            "full_name": f"Karachi Test Member {tag}",
            "home_branch_id": 1,
            "email": f"khi.{tag}@dlms.edu.pk",
            "phone": "0300-7778899",
            "address": "Test Street, Clifton, Karachi",
            "cnic": f"42101-{int(tag[:6], 16) % 9000000 + 1000000}-1",
        },
    )
    assert resp.status_code == 201, resp.get_json()
    payload = resp.get_json()
    member_id = payload["member"]["member_id"]
    assert payload["transaction"]["mode"] == "2pc"

    try:
        # Must exist on khi_db ONLY (not lhr_db or isb_db)
        assert query_one("khi_db", "SELECT member_id FROM member_core WHERE member_id = %s", (member_id,)) is not None
        assert query_one("lhr_db", "SELECT member_id FROM member_core WHERE member_id = %s", (member_id,)) is None
        assert query_one("isb_db", "SELECT member_id FROM member_core WHERE member_id = %s", (member_id,)) is None

        # Private fragment must exist on hq_db
        priv = query_one("hq_db", "SELECT email, cnic FROM member_private WHERE member_id = %s", (member_id,))
        assert priv is not None and priv["email"] == f"khi.{tag}@dlms.edu.pk"

        # Reconstruction endpoint combines both fragments
        detail = client.get(f"/api/members/{member_id}").get_json()
        assert detail["full_name"] == f"Karachi Test Member {tag}"
        assert detail["email"] == f"khi.{tag}@dlms.edu.pk"
        assert detail["core_node"] == "khi_db"
        assert detail["private_node"] == "hq_db"
    finally:
        # Clean up test member from khi_db and hq_db
        for node, sql in [
            ("khi_db", "DELETE FROM member_core WHERE member_id = %s"),
            ("hq_db", "DELETE FROM member_private WHERE member_id = %s"),
        ]:
            conn = get_raw_conn(node, autocommit=True)
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, (member_id,))
            finally:
                conn.close()


# ============================================================================
# 4. Cross-Branch 2PC Commit & Return
# ============================================================================

def test_cross_branch_2pc_commit_and_return(client):
    """Karachi member borrows Lahore copy via 2PC, then returns it via 2PC cleanly."""
    # Ensure simulate_failure is OFF
    client.post("/api/dba/simulate-failure", json={"enabled": False})

    khi_member = query_one("khi_db", "SELECT member_id FROM member_core WHERE membership_status = 'active' LIMIT 1")
    lhr_copy = query_one("lhr_db", "SELECT copy_id FROM book_copies WHERE status = 'available' LIMIT 1")
    assert khi_member and lhr_copy

    member_id = khi_member["member_id"]
    copy_id = lhr_copy["copy_id"]

    # Cross-branch Borrow (2PC)
    resp = client.post("/api/borrow", json={"member_id": member_id, "copy_id": copy_id, "loan_days": 14})
    assert resp.status_code == 201, resp.get_json()
    data = resp.get_json()
    assert data["success"] is True
    assert data["mode"] == "2pc"
    borrow_id = data["borrowing"]["borrow_id"]

    # Verify borrowing is stored on lhr_db (copy owner), copy is marked borrowed, and 0 dangling xacts
    assert query_one("lhr_db", "SELECT status FROM book_copies WHERE copy_id = %s", (copy_id,))["status"] == "borrowed"
    assert query_one("lhr_db", "SELECT borrow_id FROM borrowings WHERE borrow_id = %s", (borrow_id,)) is not None
    assert query_one("khi_db", "SELECT borrow_id FROM borrowings WHERE borrow_id = %s", (borrow_id,)) is None
    assert client.get("/api/dba/prepared-xacts").get_json()["count"] == 0

    # Cross-branch Return (2PC)
    ret = client.post("/api/return", json={"borrow_id": borrow_id})
    assert ret.status_code == 200, ret.get_json()
    ret_data = ret.get_json()
    assert ret_data["success"] is True
    assert ret_data["mode"] == "2pc"
    assert query_one("lhr_db", "SELECT status FROM book_copies WHERE copy_id = %s", (copy_id,))["status"] == "available"
    assert client.get("/api/dba/prepared-xacts").get_json()["count"] == 0


# ============================================================================
# 5. Cross-Branch 2PC Rollback Under Simulate Failure
# ============================================================================

def test_cross_branch_2pc_rollback_on_simulated_failure(client):
    """With simulate_failure=True, 2PC must rollback cleanly on BOTH nodes leaving zero drift."""
    khi_member = query_one("khi_db", "SELECT member_id FROM member_core WHERE membership_status = 'active' LIMIT 1")
    isb_copy = query_one("isb_db", "SELECT copy_id FROM book_copies WHERE status = 'available' LIMIT 1")
    assert khi_member and isb_copy

    member_id = khi_member["member_id"]
    copy_id = isb_copy["copy_id"]

    before_borrows = query_one("isb_db", "SELECT COUNT(*) AS cnt FROM borrowings")["cnt"]
    before_khi_audits = query_one("khi_db", "SELECT COUNT(*) AS cnt FROM audit_log")["cnt"]

    try:
        toggle = client.post("/api/dba/simulate-failure", json={"enabled": True})
        assert toggle.status_code == 200
        assert toggle.get_json()["simulate_failure"] is True

        resp = client.post("/api/borrow", json={"member_id": member_id, "copy_id": copy_id, "loan_days": 14})
        assert resp.status_code == 422, resp.get_json()
        data = resp.get_json()
        assert data["success"] is False
        assert data["simulated_failure"] is True
        assert any(s["action"] == "ROLLBACK PREPARED" for s in data["steps"])

        # Both nodes must be completely unchanged & 0 prepared xacts left behind
        after_borrows = query_one("isb_db", "SELECT COUNT(*) AS cnt FROM borrowings")["cnt"]
        after_khi_audits = query_one("khi_db", "SELECT COUNT(*) AS cnt FROM audit_log")["cnt"]
        assert after_borrows == before_borrows
        assert after_khi_audits == before_khi_audits
        assert query_one("isb_db", "SELECT status FROM book_copies WHERE copy_id = %s", (copy_id,))["status"] == "available"
        assert client.get("/api/dba/prepared-xacts").get_json()["count"] == 0
    finally:
        client.post("/api/dba/simulate-failure", json={"enabled": False})


# ============================================================================
# 6. Double-Borrow Prevention Under Concurrency (SELECT ... FOR UPDATE)
# ============================================================================

def test_double_borrow_prevention_concurrency(client):
    """Two simultaneous borrow attempts for the same available copy must allow exactly one winner."""
    client.post("/api/dba/simulate-failure", json={"enabled": False})

    copy_row = query_one("khi_db", "SELECT copy_id FROM book_copies WHERE status = 'available' LIMIT 1")
    m1 = query_one("khi_db", "SELECT member_id FROM member_core WHERE membership_status = 'active' ORDER BY member_id LIMIT 1")
    m2 = query_one("lhr_db", "SELECT member_id FROM member_core WHERE membership_status = 'active' ORDER BY member_id LIMIT 1")
    assert copy_row and m1 and m2

    copy_id = copy_row["copy_id"]
    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def worker(member_id):
        with app.test_client() as thread_client:
            barrier.wait()
            r = thread_client.post("/api/borrow", json={"member_id": member_id, "copy_id": copy_id, "loan_days": 14})
            with lock:
                results.append((r.status_code, r.get_json()))

    t1 = threading.Thread(target=worker, args=(m1["member_id"],))
    t2 = threading.Thread(target=worker, args=(m2["member_id"],))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    statuses = sorted([s for s, _ in results])
    assert statuses == [201, 409], f"Expected one 201 winner and one 409 conflict, got: {results}"

    winner_payload = next(payload for s, payload in results if s == 201)
    active_cnt = query_one("khi_db", "SELECT COUNT(*) AS cnt FROM borrowings WHERE copy_id = %s AND return_date IS NULL", (copy_id,))["cnt"]
    assert active_cnt == 1

    # Clean up by returning the winning loan
    ret = client.post("/api/return", json={"borrow_id": winner_payload["borrowing"]["borrow_id"]})
    assert ret.status_code == 200


# ============================================================================
# 7. Centralized Reports & EXPLAIN (VERBOSE)
# ============================================================================

def test_centralized_reports_and_explain(client):
    report_keys = [
        "branch_inventory",
        "active_borrowings",
        "overdue_fines",
        "most_borrowed",
        "members_top_borrowers",
        "cross_branch",
    ]
    for key in report_keys:
        resp = client.get(f"/api/reports/{key}")
        assert resp.status_code == 200, f"Report {key} failed"
        data = resp.get_json()
        assert data["row_count"] > 0, f"Report {key} returned 0 rows"

    inv = client.get("/api/reports/branch_inventory").get_json()
    assert len(inv["rows"]) == 3  # All 3 branches aggregated

    exp = client.get("/api/dba/explain?report=branch_inventory").get_json()
    assert exp["foreign_scan_count"] >= 3
    assert "Foreign Scan" in exp["plan_text"]


# ============================================================================
# 8. Cross-Branch Availability Search via Branch FDW
# ============================================================================

def test_cross_branch_availability_search(client):
    resp = client.get("/api/books/search-across-branches?from_branch_id=1&q=Database")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["executed_on_node"] == "khi_db"
    assert len(data["results"]) > 0
    # Results must span more than one branch node via FDW
    distinct_nodes = {r["source_node"] for r in data["results"]}
    assert len(distinct_nodes) >= 2


# ============================================================================
# 9. Dangling Prepared Transaction Inspection & Manual Resolution
# ============================================================================

def test_prepared_xact_list_and_resolve(client):
    gid = f"dlms_pytest_dangling_{uuid.uuid4().hex[:8]}"
    conn = get_raw_conn("khi_db", autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute("BEGIN")
            cur.execute("INSERT INTO audit_log (node, action, details) VALUES ('khi_db', 'TEST_DANGLING', 'Temporary prepared xact')")
            cur.execute("PREPARE TRANSACTION %s", (gid,))
    finally:
        conn.close()

    try:
        listed = client.get("/api/dba/prepared-xacts").get_json()
        assert any(x["gid"] == gid and x["node"] == "khi_db" for x in listed["prepared_xacts"])

        res = client.post("/api/dba/prepared-xacts/resolve", json={"node": "khi_db", "gid": gid, "action": "rollback"})
        assert res.status_code == 200
        assert res.get_json()["resolved"] is True

        listed_after = client.get("/api/dba/prepared-xacts").get_json()
        assert not any(x["gid"] == gid for x in listed_after["prepared_xacts"])
    finally:
        # Safety net cleanup if assertion failed before resolve
        conn = get_raw_conn("khi_db", autocommit=True)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_prepared_xacts WHERE gid = %s", (gid,))
                if cur.fetchone():
                    cur.execute("ROLLBACK PREPARED %s", (gid,))
        finally:
            conn.close()


# ============================================================================
# 10. Consistency Checker & HTML Pages
# ============================================================================

def test_consistency_checker_all_pass(client):
    resp = client.get("/api/dba/consistency")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["overall_status"] == "PASS", data
    assert data["failed"] == 0
    assert data["passed"] == data["total"] == 10


def test_all_ui_pages_render(client):
    for path in ["/", "/books", "/members", "/borrow", "/reports", "/dba"]:
        r = client.get(path)
        assert r.status_code == 200, f"Page {path} returned {r.status_code}"
        assert b"DLMS" in r.data
