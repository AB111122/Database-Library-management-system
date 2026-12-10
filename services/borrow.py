"""Borrow, Return, and Renew service implementing Local Transactions, Two-Phase Commit (2PC),
SELECT ... FOR UPDATE concurrency control, and DBA failure simulation.
"""

import threading
import time
import uuid
from datetime import date, timedelta

from psycopg2.extras import RealDictCursor

from db import (
    NODES,
    branch_id_to_node,
    get_conn,
    get_raw_conn,
    log_audit,
    query_all,
    query_one,
    serialize_row,
)

FINE_PER_DAY_RS = 10

_sim_lock = threading.Lock()
_simulate_failure_enabled = False


class SimulatedPrepareFailure(RuntimeError):
    """Raised intentionally when DBA Simulate-Failure mode is active during 2PC Phase 1."""


class ConflictError(RuntimeError):
    """Raised on business conflicts such as double-borrowing or already-returned copies."""


def get_simulate_failure() -> bool:
    with _sim_lock:
        return _simulate_failure_enabled


def set_simulate_failure(enabled: bool) -> bool:
    global _simulate_failure_enabled
    with _sim_lock:
        _simulate_failure_enabled = bool(enabled)
        return _simulate_failure_enabled


def list_borrowings(status: str | None = None, branch_id: int | None = None, cross_branch_only: bool = False) -> list[dict]:
    conditions = []
    params = []

    if status == "active":
        conditions.append("br.return_date IS NULL")
    elif status == "overdue":
        conditions.append("br.return_date IS NULL AND br.due_date < CURRENT_DATE")
    elif status == "returned":
        conditions.append("br.return_date IS NOT NULL")

    if branch_id is not None:
        bid = int(branch_id)
        conditions.append("(br.copy_branch_id = %s OR br.member_branch_id = %s)")
        params.extend([bid, bid])

    if cross_branch_only:
        conditions.append("br.member_branch_id <> br.copy_branch_id")

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = f"""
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
            br.return_date,
            br.fine_amount,
            GREATEST(0, (COALESCE(br.return_date, CURRENT_DATE) - br.due_date))::INT AS days_overdue,
            CASE
                WHEN br.return_date IS NULL AND br.due_date < CURRENT_DATE
                    THEN ((CURRENT_DATE - br.due_date) * {FINE_PER_DAY_RS})::NUMERIC(10, 2)
                ELSE br.fine_amount
            END AS calculated_fine_rs,
            CASE
                WHEN br.return_date IS NULL AND br.due_date < CURRENT_DATE THEN 'overdue'
                ELSE br.status
            END AS effective_status,
            br.source_node
        FROM all_borrowings br
        JOIN all_book_copies c ON c.copy_id = br.copy_id
        JOIN book_catalog bc ON bc.isbn = c.isbn
        JOIN all_member_core mc ON mc.member_id = br.member_id
        JOIN branches mb ON mb.branch_id = br.member_branch_id
        JOIN branches cb ON cb.branch_id = br.copy_branch_id
        {where_clause}
        ORDER BY (br.return_date IS NOT NULL) ASC, br.due_date ASC, br.borrow_id DESC
    """
    return query_all("hq_db", sql, params or None)


def borrow_book(
    member_id: int,
    copy_id: int,
    loan_days: int = 14,
    simulate_failure: bool | None = None,
) -> dict:
    """Borrow a physical copy.
    - Same branch (member_branch_id == copy_branch_id): Local ACID transaction with SELECT ... FOR UPDATE.
    - Cross branch (member_branch_id != copy_branch_id): Distributed Two-Phase Commit (2PC) across
      copy_branch_node (borrowings + book_copies + audit_log) and member_branch_node (member check + audit_log).
    """
    try:
        member_id = int(member_id)
        copy_id = int(copy_id)
        loan_days = int(loan_days)
    except (TypeError, ValueError):
        raise ValueError("member_id, copy_id, and loan_days must be valid integers.")

    if not (1 <= loan_days <= 60):
        raise ValueError("loan_days must be between 1 and 60.")

    member = query_one("hq_db", "SELECT * FROM all_member_core WHERE member_id = %s", (member_id,))
    if not member:
        raise LookupError(f"Member ID {member_id} not found across branch fragments.")
    if member["membership_status"] != "active":
        raise ConflictError(f"Member '{member['full_name']}' is '{member['membership_status']}' and cannot borrow books.")

    copy_info = query_one(
        "hq_db",
        """
        SELECT c.copy_id, c.isbn, c.branch_id, c.status, c.shelf_location, bc.title
        FROM all_book_copies c
        JOIN book_catalog bc ON bc.isbn = c.isbn
        WHERE c.copy_id = %s
        """,
        (copy_id,),
    )
    if not copy_info:
        raise LookupError(f"Copy ID {copy_id} not found across branch fragments.")

    member_bid = member["home_branch_id"]
    copy_bid = copy_info["branch_id"]
    member_node = branch_id_to_node(member_bid)
    copy_node = branch_id_to_node(copy_bid)

    today = date.today()
    due_date = today + timedelta(days=loan_days)

    steps = []
    t_start = time.perf_counter()

    def record(phase: str, node: str, action: str, status: str, detail: str):
        steps.append({
            "phase": phase,
            "node": node,
            "action": action,
            "status": status,
            "elapsed_ms": round((time.perf_counter() - t_start) * 1000, 2),
            "detail": detail,
        })

    # =========================================================================
    # CASE 1: LOCAL TRANSACTION (Member and Copy belong to the same branch)
    # =========================================================================
    if member_bid == copy_bid:
        record("Routing", "coordinator", "LOCAL_TX_SELECTED", "ok", f"Member and copy both belong to {copy_node} (branch {copy_bid}).")
        with get_conn(copy_node) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT copy_id, isbn, branch_id, status FROM book_copies WHERE copy_id = %s FOR UPDATE",
                    (copy_id,),
                )
                locked = cur.fetchone()
                if not locked:
                    raise LookupError(f"Copy {copy_id} not found on {copy_node}.")
                if locked["status"] != "available":
                    raise ConflictError(f"Copy #{copy_id} ('{copy_info['title']}') is currently '{locked['status']}' and cannot be borrowed.")
                record("Lock", copy_node, "SELECT FOR UPDATE", "ok", f"Acquired row lock on book_copies.copy_id={copy_id} (status=available).")

                cur.execute(
                    """
                    INSERT INTO borrowings (
                        copy_id, member_id, member_branch_id, copy_branch_id,
                        borrow_date, due_date, return_date, fine_amount, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, NULL, 0, 'active')
                    RETURNING borrow_id, copy_id, member_id, member_branch_id, copy_branch_id, borrow_date, due_date, status
                    """,
                    (copy_id, member_id, member_bid, copy_bid, today, due_date),
                )
                borrowing = serialize_row(cur.fetchone())
                cur.execute("UPDATE book_copies SET status = 'borrowed' WHERE copy_id = %s", (copy_id,))
                log_audit(
                    copy_node,
                    "LOCAL_BORROW",
                    f"Member {member_id} ({member['full_name']}) borrowed copy {copy_id} ('{copy_info['title']}'). Borrow #{borrowing['borrow_id']}.",
                    cur=cur,
                )
                record("Execute", copy_node, "INSERT + UPDATE", "ok", f"Inserted borrowing #{borrowing['borrow_id']} and marked copy #{copy_id} borrowed.")
        record("Commit", copy_node, "COMMIT", "ok", f"Local ACID transaction committed on {copy_node}.")

        return {
            "success": True,
            "mode": "local",
            "borrowing": {**borrowing, "title": copy_info["title"], "member_name": member["full_name"]},
            "participants": [copy_node],
            "steps": steps,
        }

    # =========================================================================
    # CASE 2: CROSS-BRANCH TWO-PHASE COMMIT (2PC)
    # =========================================================================
    fail_flag = get_simulate_failure() if simulate_failure is None else bool(simulate_failure)
    gid_base = f"dlms_borrow_{uuid.uuid4().hex[:12]}"
    gid_copy = f"{gid_base}_{NODES[copy_node]['prefix']}"
    gid_member = f"{gid_base}_{NODES[member_node]['prefix']}"

    record(
        "Routing",
        "coordinator",
        "2PC_INIT",
        "ok",
        f"Cross-branch borrow detected: member on {member_node} (branch {member_bid}) borrowing copy on {copy_node} (branch {copy_bid}). GID base: {gid_base}.",
    )

    c_conn = get_raw_conn(copy_node, autocommit=True)
    m_conn = get_raw_conn(member_node, autocommit=True)
    c_in_tx = m_in_tx = False
    c_prepared = m_prepared = False
    borrowing = None

    try:
        # Phase 1A: Participant 1 = Copy Owner Branch (locks copy, inserts borrowing, marks borrowed)
        c_cur = c_conn.cursor(cursor_factory=RealDictCursor)
        c_cur.execute("BEGIN")
        c_in_tx = True

        c_cur.execute(
            "SELECT copy_id, isbn, branch_id, status FROM book_copies WHERE copy_id = %s FOR UPDATE",
            (copy_id,),
        )
        locked = c_cur.fetchone()
        if not locked:
            raise LookupError(f"Copy {copy_id} not found on {copy_node}.")
        if locked["status"] != "available":
            raise ConflictError(f"Copy #{copy_id} ('{copy_info['title']}') is already '{locked['status']}'.")
        record("Phase 1: Prepare", copy_node, "SELECT FOR UPDATE", "ok", f"Locked copy #{copy_id} on {copy_node} (status=available).")

        c_cur.execute(
            """
            INSERT INTO borrowings (
                copy_id, member_id, member_branch_id, copy_branch_id,
                borrow_date, due_date, return_date, fine_amount, status
            ) VALUES (%s, %s, %s, %s, %s, %s, NULL, 0, 'active')
            RETURNING borrow_id, copy_id, member_id, member_branch_id, copy_branch_id, borrow_date, due_date, status
            """,
            (copy_id, member_id, member_bid, copy_bid, today, due_date),
        )
        borrowing = serialize_row(c_cur.fetchone())
        c_cur.execute("UPDATE book_copies SET status = 'borrowed' WHERE copy_id = %s", (copy_id,))
        log_audit(
            copy_node,
            "2PC_CROSS_BORROW_COPY",
            f"Prepared cross-branch borrow #{borrowing['borrow_id']} (GID {gid_copy}): member {member_id} ({member_node}) -> copy {copy_id}.",
            cur=c_cur,
        )
        c_cur.execute("PREPARE TRANSACTION %s", (gid_copy,))
        c_in_tx = False
        c_prepared = True
        record(
            "Phase 1: Prepare",
            copy_node,
            "PREPARE TRANSACTION",
            "ok",
            f"Prepared borrowing #{borrowing['borrow_id']} & copy lock on {copy_node} (GID: {gid_copy}).",
        )

        # Phase 1B: Participant 2 = Member Home Branch (verifies member & logs cross-branch audit entry)
        m_cur = m_conn.cursor(cursor_factory=RealDictCursor)
        m_cur.execute("BEGIN")
        m_in_tx = True

        m_cur.execute("SELECT member_id, full_name, membership_status FROM member_core WHERE member_id = %s FOR SHARE", (member_id,))
        m_row = m_cur.fetchone()
        if not m_row or m_row["membership_status"] != "active":
            raise ConflictError(f"Member {member_id} is no longer active on {member_node}.")

        log_audit(
            member_node,
            "2PC_CROSS_BORROW_MEMBER",
            f"Cross-branch borrow #{borrowing['borrow_id']} (GID {gid_member}): member {member_id} borrowed copy {copy_id} from {copy_node}.",
            cur=m_cur,
        )

        if fail_flag:
            record(
                "Phase 1: Prepare",
                member_node,
                "SIMULATED_FAILURE",
                "error",
                f"Simulate-Failure toggle forced participant {member_node} to fail at PREPARE stage!",
            )
            raise SimulatedPrepareFailure(
                f"Simulated failure on second participant ({member_node}) during 2PC PREPARE phase. "
                f"Triggering ROLLBACK PREPARED on {copy_node} to maintain distributed consistency."
            )

        m_cur.execute("PREPARE TRANSACTION %s", (gid_member,))
        m_in_tx = False
        m_prepared = True
        record(
            "Phase 1: Prepare",
            member_node,
            "PREPARE TRANSACTION",
            "ok",
            f"Prepared member verification & audit log on {member_node} (GID: {gid_member}).",
        )

        # Phase 2: All participants voted YES -> COMMIT PREPARED everywhere
        c_cur.execute("COMMIT PREPARED %s", (gid_copy,))
        c_prepared = False
        record("Phase 2: Commit", copy_node, "COMMIT PREPARED", "ok", f"Committed prepared transaction {gid_copy} on {copy_node}.")

        m_cur.execute("COMMIT PREPARED %s", (gid_member,))
        m_prepared = False
        record("Phase 2: Commit", member_node, "COMMIT PREPARED", "ok", f"Committed prepared transaction {gid_member} on {member_node}.")

        return {
            "success": True,
            "mode": "2pc",
            "gid_copy": gid_copy,
            "gid_member": gid_member,
            "borrowing": {**borrowing, "title": copy_info["title"], "member_name": member["full_name"]},
            "participants": [copy_node, member_node],
            "steps": steps,
        }

    except Exception as exc:
        # Phase 2 Abort: Rollback active or prepared transactions cleanly on BOTH nodes
        if m_in_tx:
            try:
                m_conn.cursor().execute("ROLLBACK")
                record("Phase 2: Rollback", member_node, "ROLLBACK", "rolled_back", f"Rolled back uncommitted transaction on {member_node}.")
            except Exception:
                pass
        if m_prepared:
            try:
                m_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_member,))
                record("Phase 2: Rollback", member_node, "ROLLBACK PREPARED", "rolled_back", f"Rolled back prepared transaction {gid_member} on {member_node}.")
            except Exception:
                pass
        if c_in_tx:
            try:
                c_conn.cursor().execute("ROLLBACK")
                record("Phase 2: Rollback", copy_node, "ROLLBACK", "rolled_back", f"Rolled back uncommitted transaction on {copy_node}.")
            except Exception:
                pass
        if c_prepared:
            try:
                c_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_copy,))
                record("Phase 2: Rollback", copy_node, "ROLLBACK PREPARED", "rolled_back", f"Rolled back prepared transaction {gid_copy} on {copy_node}. Copy #{copy_id} remains available.")
            except Exception:
                pass

        if isinstance(exc, SimulatedPrepareFailure):
            return {
                "success": False,
                "simulated_failure": True,
                "mode": "2pc",
                "error": str(exc),
                "gid_copy": gid_copy,
                "gid_member": gid_member,
                "participants": [copy_node, member_node],
                "steps": steps,
            }
        raise
    finally:
        c_conn.close()
        m_conn.close()


def return_book(borrow_id: int, simulate_failure: bool | None = None) -> dict:
    """Return a borrowed copy, calculating Rs 10/day overdue fine. Uses 2PC if cross-branch."""
    try:
        borrow_id = int(borrow_id)
    except (TypeError, ValueError):
        raise ValueError("borrow_id must be an integer.")

    br = query_one(
        "hq_db",
        """
        SELECT br.*, bc.title, mc.full_name AS member_name
        FROM all_borrowings br
        JOIN all_book_copies c ON c.copy_id = br.copy_id
        JOIN book_catalog bc ON bc.isbn = c.isbn
        JOIN all_member_core mc ON mc.member_id = br.member_id
        WHERE br.borrow_id = %s
        """,
        (borrow_id,),
    )
    if not br:
        raise LookupError(f"Borrowing #{borrow_id} not found.")
    if br["return_date"] is not None or br["status"] == "returned":
        raise ConflictError(f"Borrowing #{borrow_id} has already been returned on {br['return_date']}.")

    copy_bid = br["copy_branch_id"]
    member_bid = br["member_branch_id"]
    copy_node = branch_id_to_node(copy_bid)
    member_node = branch_id_to_node(member_bid)

    today = date.today()
    due_date = date.fromisoformat(br["due_date"]) if isinstance(br["due_date"], str) else br["due_date"]
    days_overdue = max(0, (today - due_date).days)
    fine_amount = days_overdue * FINE_PER_DAY_RS

    steps = []
    t_start = time.perf_counter()

    def record(phase, node, action, status, detail):
        steps.append({
            "phase": phase,
            "node": node,
            "action": action,
            "status": status,
            "elapsed_ms": round((time.perf_counter() - t_start) * 1000, 2),
            "detail": detail,
        })

    # Local return
    if copy_bid == member_bid:
        record("Routing", "coordinator", "LOCAL_TX_SELECTED", "ok", f"Local return on {copy_node}.")
        with get_conn(copy_node) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT borrow_id, return_date FROM borrowings WHERE borrow_id = %s FOR UPDATE", (borrow_id,))
                locked = cur.fetchone()
                if not locked or locked["return_date"] is not None:
                    raise ConflictError(f"Borrowing #{borrow_id} was already returned.")
                cur.execute(
                    """
                    UPDATE borrowings
                    SET return_date = %s, fine_amount = %s, status = 'returned'
                    WHERE borrow_id = %s
                    RETURNING borrow_id, copy_id, member_id, borrow_date, due_date, return_date, fine_amount, status
                    """,
                    (today, fine_amount, borrow_id),
                )
                updated = serialize_row(cur.fetchone())
                cur.execute("UPDATE book_copies SET status = 'available' WHERE copy_id = %s", (br["copy_id"],))
                log_audit(
                    copy_node,
                    "LOCAL_RETURN",
                    f"Returned borrow #{borrow_id} (copy {br['copy_id']}). Overdue days={days_overdue}, fine=Rs {fine_amount}.",
                    cur=cur,
                )
                record("Execute", copy_node, "UPDATE borrowings + book_copies", "ok", f"Marked borrow #{borrow_id} returned (fine Rs {fine_amount}) & copy #{br['copy_id']} available.")
        record("Commit", copy_node, "COMMIT", "ok", f"Local return committed on {copy_node}.")
        return {
            "success": True,
            "mode": "local",
            "borrowing": {**updated, "days_overdue": days_overdue, "title": br["title"], "member_name": br["member_name"]},
            "participants": [copy_node],
            "steps": steps,
        }

    # Cross-branch return via 2PC
    fail_flag = get_simulate_failure() if simulate_failure is None else bool(simulate_failure)
    gid_base = f"dlms_return_{uuid.uuid4().hex[:12]}"
    gid_copy = f"{gid_base}_{NODES[copy_node]['prefix']}"
    gid_member = f"{gid_base}_{NODES[member_node]['prefix']}"

    record("Routing", "coordinator", "2PC_INIT", "ok", f"Cross-branch return via 2PC across {copy_node} and {member_node} (fine Rs {fine_amount}).")

    c_conn = get_raw_conn(copy_node, autocommit=True)
    m_conn = get_raw_conn(member_node, autocommit=True)
    c_in_tx = m_in_tx = c_prepared = m_prepared = False
    updated = None

    try:
        c_cur = c_conn.cursor(cursor_factory=RealDictCursor)
        c_cur.execute("BEGIN")
        c_in_tx = True
        c_cur.execute("SELECT borrow_id, return_date FROM borrowings WHERE borrow_id = %s FOR UPDATE", (borrow_id,))
        locked = c_cur.fetchone()
        if not locked or locked["return_date"] is not None:
            raise ConflictError(f"Borrowing #{borrow_id} was already returned.")

        c_cur.execute(
            """
            UPDATE borrowings
            SET return_date = %s, fine_amount = %s, status = 'returned'
            WHERE borrow_id = %s
            RETURNING borrow_id, copy_id, member_id, borrow_date, due_date, return_date, fine_amount, status
            """,
            (today, fine_amount, borrow_id),
        )
        updated = serialize_row(c_cur.fetchone())
        c_cur.execute("UPDATE book_copies SET status = 'available' WHERE copy_id = %s", (br["copy_id"],))
        log_audit(
            copy_node,
            "2PC_CROSS_RETURN_COPY",
            f"Prepared cross-branch return #{borrow_id} (GID {gid_copy}). Copy {br['copy_id']} available, fine=Rs {fine_amount}.",
            cur=c_cur,
        )
        c_cur.execute("PREPARE TRANSACTION %s", (gid_copy,))
        c_in_tx = False
        c_prepared = True
        record("Phase 1: Prepare", copy_node, "PREPARE TRANSACTION", "ok", f"Prepared return & copy release on {copy_node} ({gid_copy}).")

        m_cur = m_conn.cursor()
        m_cur.execute("BEGIN")
        m_in_tx = True
        log_audit(
            member_node,
            "2PC_CROSS_RETURN_MEMBER",
            f"Member {br['member_id']} returned cross-branch copy {br['copy_id']} to {copy_node} (borrow #{borrow_id}, fine=Rs {fine_amount}).",
            cur=m_cur,
        )
        if fail_flag:
            record("Phase 1: Prepare", member_node, "SIMULATED_FAILURE", "error", f"Simulate-Failure forced {member_node} to fail during return PREPARE!")
            raise SimulatedPrepareFailure(
                f"Simulated failure on {member_node} during 2PC return PREPARE. Rolling back {copy_node}."
            )

        m_cur.execute("PREPARE TRANSACTION %s", (gid_member,))
        m_in_tx = False
        m_prepared = True
        record("Phase 1: Prepare", member_node, "PREPARE TRANSACTION", "ok", f"Prepared return audit log on {member_node} ({gid_member}).")

        c_cur.execute("COMMIT PREPARED %s", (gid_copy,))
        c_prepared = False
        record("Phase 2: Commit", copy_node, "COMMIT PREPARED", "ok", f"Committed {gid_copy} on {copy_node}.")

        m_cur.execute("COMMIT PREPARED %s", (gid_member,))
        m_prepared = False
        record("Phase 2: Commit", member_node, "COMMIT PREPARED", "ok", f"Committed {gid_member} on {member_node}.")

        return {
            "success": True,
            "mode": "2pc",
            "gid_copy": gid_copy,
            "gid_member": gid_member,
            "borrowing": {**updated, "days_overdue": days_overdue, "title": br["title"], "member_name": br["member_name"]},
            "participants": [copy_node, member_node],
            "steps": steps,
        }
    except Exception as exc:
        if m_in_tx:
            try:
                m_conn.cursor().execute("ROLLBACK")
                record("Phase 2: Rollback", member_node, "ROLLBACK", "rolled_back", f"Rolled back on {member_node}.")
            except Exception:
                pass
        if m_prepared:
            try:
                m_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_member,))
                record("Phase 2: Rollback", member_node, "ROLLBACK PREPARED", "rolled_back", f"Rolled back {gid_member} on {member_node}.")
            except Exception:
                pass
        if c_in_tx:
            try:
                c_conn.cursor().execute("ROLLBACK")
                record("Phase 2: Rollback", copy_node, "ROLLBACK", "rolled_back", f"Rolled back on {copy_node}.")
            except Exception:
                pass
        if c_prepared:
            try:
                c_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_copy,))
                record("Phase 2: Rollback", copy_node, "ROLLBACK PREPARED", "rolled_back", f"Rolled back {gid_copy} on {copy_node}.")
            except Exception:
                pass

        if isinstance(exc, SimulatedPrepareFailure):
            return {
                "success": False,
                "simulated_failure": True,
                "mode": "2pc",
                "error": str(exc),
                "gid_copy": gid_copy,
                "gid_member": gid_member,
                "participants": [copy_node, member_node],
                "steps": steps,
            }
        raise
    finally:
        c_conn.close()
        m_conn.close()


def renew_borrowing(borrow_id: int, extra_days: int = 7) -> dict:
    """Extend the due date of an active borrowing on its owning copy branch."""
    try:
        borrow_id = int(borrow_id)
        extra_days = int(extra_days)
    except (TypeError, ValueError):
        raise ValueError("borrow_id and extra_days must be integers.")
    if not (1 <= extra_days <= 30):
        raise ValueError("extra_days must be between 1 and 30.")

    br = query_one("hq_db", "SELECT * FROM all_borrowings WHERE borrow_id = %s", (borrow_id,))
    if not br:
        raise LookupError(f"Borrowing #{borrow_id} not found.")
    if br["return_date"] is not None or br["status"] == "returned":
        raise ConflictError(f"Cannot renew borrowing #{borrow_id}: book already returned.")

    copy_node = branch_id_to_node(br["copy_branch_id"])
    with get_conn(copy_node) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                UPDATE borrowings
                SET due_date = due_date + (%s * INTERVAL '1 day'),
                    status = CASE
                        WHEN (due_date + (%s * INTERVAL '1 day'))::DATE >= CURRENT_DATE THEN 'active'
                        ELSE 'overdue'
                    END
                WHERE borrow_id = %s AND return_date IS NULL
                RETURNING borrow_id, copy_id, member_id, borrow_date, due_date, status
                """,
                (extra_days, extra_days, borrow_id),
            )
            updated = serialize_row(cur.fetchone())
            if not updated:
                raise ConflictError(f"Borrowing #{borrow_id} could not be renewed.")
            log_audit(
                copy_node,
                "RENEW_BORROW",
                f"Renewed borrow #{borrow_id} by {extra_days} days; new due_date={updated['due_date']}.",
                cur=cur,
            )

    return {
        "success": True,
        "node": copy_node,
        "borrowing": updated,
    }
