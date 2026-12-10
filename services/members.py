"""Members service handling vertical fragmentation (member_core on branch + member_private on HQ) with 2PC."""

import time
import uuid
import psycopg2
from psycopg2.extras import RealDictCursor

from db import (
    NODES,
    branch_id_to_node,
    get_raw_conn,
    log_audit,
    query_all,
    query_one,
    serialize_row,
)


def list_members(branch_id: int | None = None, search: str | None = None) -> list[dict]:
    """List reconstructed members (joined across member_core and HQ member_private)."""
    conditions = []
    params = []

    if search:
        like = f"%{search.strip()}%"
        conditions.append("(m.full_name ILIKE %s OR m.email ILIKE %s OR m.cnic ILIKE %s OR CAST(m.member_id AS TEXT) ILIKE %s)")
        params.extend([like, like, like, like])

    if branch_id is not None:
        node = branch_id_to_node(branch_id)
        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        # Uses branch's local vertical-reconstruction FDW view (local member_core + remote hq_member_private)
        sql = f"""
            SELECT
                m.member_id,
                m.full_name,
                m.home_branch_id,
                b.branch_name,
                b.city AS branch_city,
                m.membership_status,
                m.joined_date,
                m.email,
                m.phone,
                m.address,
                m.cnic,
                m.core_node,
                m.private_node
            FROM v_branch_members_full m
            JOIN branches b ON b.branch_id = m.home_branch_id
            {where_clause}
            ORDER BY m.member_id ASC
        """
        return query_all(node, sql, params or None)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = f"""
        SELECT
            m.member_id,
            m.full_name,
            m.home_branch_id,
            m.branch_name,
            m.branch_city,
            m.membership_status,
            m.joined_date,
            m.email,
            m.phone,
            m.address,
            m.cnic,
            m.core_node,
            m.private_node
        FROM all_members m
        {where_clause}
        ORDER BY m.home_branch_id ASC, m.member_id ASC
    """
    return query_all("hq_db", sql, params or None)


def get_member(member_id: int) -> dict | None:
    """Reconstruct a single member from vertical + horizontal fragments with field provenance and borrowing history."""
    member = query_one("hq_db", "SELECT * FROM all_members WHERE member_id = %s", (member_id,))
    if not member:
        return None

    borrowings = query_all(
        "hq_db",
        """
        SELECT
            br.borrow_id,
            br.copy_id,
            bc.isbn,
            bc.title,
            br.copy_branch_id,
            cb.branch_name AS copy_branch_name,
            (br.member_branch_id <> br.copy_branch_id) AS is_cross_branch,
            br.borrow_date,
            br.due_date,
            br.return_date,
            br.fine_amount,
            CASE
                WHEN br.return_date IS NULL AND br.due_date < CURRENT_DATE THEN 'overdue'
                ELSE br.status
            END AS effective_status,
            br.source_node
        FROM all_borrowings br
        JOIN all_book_copies c ON c.copy_id = br.copy_id
        JOIN book_catalog bc ON bc.isbn = c.isbn
        JOIN branches cb ON cb.branch_id = br.copy_branch_id
        WHERE br.member_id = %s
        ORDER BY br.borrow_date DESC, br.borrow_id DESC
        """,
        (member_id,),
    )

    core_node = member["core_node"]
    member["fragment_provenance"] = {
        "member_id": f"{core_node}.member_core & hq_db.member_private (Join Key)",
        "full_name": f"{core_node}.member_core (Vertical Fragment #1)",
        "home_branch_id": f"{core_node}.member_core (Horizontal Partition Key)",
        "membership_status": f"{core_node}.member_core (Vertical Fragment #1)",
        "joined_date": f"{core_node}.member_core (Vertical Fragment #1)",
        "email": "hq_db.member_private (Vertical Fragment #2 - PII)",
        "phone": "hq_db.member_private (Vertical Fragment #2 - PII)",
        "address": "hq_db.member_private (Vertical Fragment #2 - PII)",
        "cnic": "hq_db.member_private (Vertical Fragment #2 - PII)",
    }
    member["borrowings"] = borrowings
    return member


def register_member(data: dict) -> dict:
    """Register a member across two nodes using Two-Phase Commit (2PC):
    - Participant 1 (<branch_node>): INSERT INTO member_core + audit_log
    - Participant 2 (hq_db):         INSERT INTO member_private + audit_log
    """
    full_name = (data.get("full_name") or "").strip()
    home_branch_id = data.get("home_branch_id")
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip()
    address = (data.get("address") or "").strip()
    cnic = (data.get("cnic") or "").strip()
    membership_status = (data.get("membership_status") or "active").strip().lower()

    if not all([full_name, email, phone, address, cnic]) or home_branch_id is None:
        raise ValueError("All fields (full_name, home_branch_id, email, phone, address, cnic) are required.")
    if membership_status not in ("active", "suspended", "expired"):
        raise ValueError("membership_status must be 'active', 'suspended', or 'expired'.")

    branch_node = branch_id_to_node(home_branch_id)
    bid = int(home_branch_id)
    gid_base = f"dlms_member_reg_{uuid.uuid4().hex[:12]}"
    gid_branch = f"{gid_base}_{NODES[branch_node]['prefix']}"
    gid_hq = f"{gid_base}_hq"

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

    b_conn = get_raw_conn(branch_node, autocommit=True)
    hq_conn = get_raw_conn("hq_db", autocommit=True)
    b_in_tx = False
    hq_in_tx = False
    b_prepared = False
    hq_prepared = False

    try:
        # Phase 1A: Branch node (Vertical Fragment #1 + Horizontal Partition)
        b_cur = b_conn.cursor(cursor_factory=RealDictCursor)
        b_cur.execute("BEGIN")
        b_in_tx = True
        b_cur.execute(
            """
            INSERT INTO member_core (full_name, home_branch_id, membership_status)
            VALUES (%s, %s, %s)
            RETURNING member_id, full_name, home_branch_id, membership_status, joined_date
            """,
            (full_name, bid, membership_status),
        )
        core_row = serialize_row(b_cur.fetchone())
        member_id = core_row["member_id"]
        log_audit(
            branch_node,
            "2PC_MEMBER_REGISTER",
            f"Prepared member_core for {full_name} (ID {member_id}, GID {gid_branch}).",
            cur=b_cur,
        )
        b_cur.execute("PREPARE TRANSACTION %s", (gid_branch,))
        b_in_tx = False
        b_prepared = True
        record("Phase 1: Prepare", branch_node, "PREPARE TRANSACTION", "ok", f"Prepared member_core (ID {member_id}) with GID {gid_branch}")

        # Phase 1B: HQ node (Vertical Fragment #2 - Private PII)
        hq_cur = hq_conn.cursor(cursor_factory=RealDictCursor)
        hq_cur.execute("BEGIN")
        hq_in_tx = True
        try:
            hq_cur.execute(
                """
                INSERT INTO member_private (member_id, email, phone, address, cnic)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING member_id, email, phone, address, cnic
                """,
                (member_id, email, phone, address, cnic),
            )
        except psycopg2.errors.UniqueViolation as exc:
            raise ValueError(f"Duplicate email or CNIC on HQ member_private: {exc.pgerror.splitlines()[0]}")

        priv_row = serialize_row(hq_cur.fetchone())
        log_audit(
            "hq_db",
            "2PC_MEMBER_PRIVATE",
            f"Prepared member_private for member_id {member_id} (GID {gid_hq}).",
            cur=hq_cur,
        )
        hq_cur.execute("PREPARE TRANSACTION %s", (gid_hq,))
        hq_in_tx = False
        hq_prepared = True
        record("Phase 1: Prepare", "hq_db", "PREPARE TRANSACTION", "ok", f"Prepared member_private for ID {member_id} with GID {gid_hq}")

        # Phase 2: Commit both prepared transactions
        b_cur.execute("COMMIT PREPARED %s", (gid_branch,))
        b_prepared = False
        record("Phase 2: Commit", branch_node, "COMMIT PREPARED", "ok", f"Committed {gid_branch} on {branch_node}")

        hq_cur.execute("COMMIT PREPARED %s", (gid_hq,))
        hq_prepared = False
        record("Phase 2: Commit", "hq_db", "COMMIT PREPARED", "ok", f"Committed {gid_hq} on hq_db")

        return {
            "member": {
                **core_row,
                **priv_row,
                "core_node": branch_node,
                "private_node": "hq_db",
            },
            "transaction": {
                "mode": "2pc",
                "gid_branch": gid_branch,
                "gid_hq": gid_hq,
                "participants": [branch_node, "hq_db"],
                "steps": steps,
            },
        }

    except Exception as exc:
        record("Phase 1: Error", "coordinator", "ABORT", "error", str(exc))
        # Rollback any active or prepared work cleanly across both nodes
        if hq_in_tx:
            try:
                hq_conn.cursor().execute("ROLLBACK")
            except Exception:
                pass
        if hq_prepared:
            try:
                hq_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_hq,))
                record("Phase 2: Rollback", "hq_db", "ROLLBACK PREPARED", "rolled_back", f"Rolled back {gid_hq}")
            except Exception:
                pass
        if b_in_tx:
            try:
                b_conn.cursor().execute("ROLLBACK")
            except Exception:
                pass
        if b_prepared:
            try:
                b_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_branch,))
                record("Phase 2: Rollback", branch_node, "ROLLBACK PREPARED", "rolled_back", f"Rolled back {gid_branch}")
            except Exception:
                pass
        raise
    finally:
        b_conn.close()
        hq_conn.close()


def update_member(member_id: int, data: dict) -> dict:
    """Update a member across member_core (branch) and member_private (HQ) atomically via 2PC."""
    existing = query_one("hq_db", "SELECT * FROM all_members WHERE member_id = %s", (member_id,))
    if not existing:
        raise LookupError(f"Member {member_id} not found.")

    branch_node = existing["core_node"]
    full_name = (data.get("full_name") if data.get("full_name") is not None else existing["full_name"]).strip()
    membership_status = (
        data.get("membership_status") if data.get("membership_status") is not None else existing["membership_status"]
    ).strip().lower()
    email = (data.get("email") if data.get("email") is not None else existing["email"]).strip().lower()
    phone = (data.get("phone") if data.get("phone") is not None else existing["phone"]).strip()
    address = (data.get("address") if data.get("address") is not None else existing["address"]).strip()
    cnic = (data.get("cnic") if data.get("cnic") is not None else existing["cnic"]).strip()

    if membership_status not in ("active", "suspended", "expired"):
        raise ValueError("membership_status must be 'active', 'suspended', or 'expired'.")
    if not all([full_name, email, phone, address, cnic]):
        raise ValueError("Member fields cannot be empty.")

    gid_base = f"dlms_member_upd_{uuid.uuid4().hex[:12]}"
    gid_branch = f"{gid_base}_{NODES[branch_node]['prefix']}"
    gid_hq = f"{gid_base}_hq"

    b_conn = get_raw_conn(branch_node, autocommit=True)
    hq_conn = get_raw_conn("hq_db", autocommit=True)
    b_in_tx = hq_in_tx = b_prepared = hq_prepared = False

    try:
        b_cur = b_conn.cursor()
        b_cur.execute("BEGIN")
        b_in_tx = True
        b_cur.execute(
            "UPDATE member_core SET full_name = %s, membership_status = %s WHERE member_id = %s",
            (full_name, membership_status, member_id),
        )
        log_audit(branch_node, "2PC_MEMBER_UPDATE", f"Updated member_core for ID {member_id}.", cur=b_cur)
        b_cur.execute("PREPARE TRANSACTION %s", (gid_branch,))
        b_in_tx = False
        b_prepared = True

        hq_cur = hq_conn.cursor()
        hq_cur.execute("BEGIN")
        hq_in_tx = True
        try:
            hq_cur.execute(
                "UPDATE member_private SET email = %s, phone = %s, address = %s, cnic = %s WHERE member_id = %s",
                (email, phone, address, cnic, member_id),
            )
        except psycopg2.errors.UniqueViolation as exc:
            raise ValueError(f"Email or CNIC already belongs to another member: {exc.pgerror.splitlines()[0]}")
        log_audit("hq_db", "2PC_MEMBER_UPDATE", f"Updated member_private for ID {member_id}.", cur=hq_cur)
        hq_cur.execute("PREPARE TRANSACTION %s", (gid_hq,))
        hq_in_tx = False
        hq_prepared = True

        b_cur.execute("COMMIT PREPARED %s", (gid_branch,))
        b_prepared = False
        hq_cur.execute("COMMIT PREPARED %s", (gid_hq,))
        hq_prepared = False

        return get_member(member_id)
    except Exception:
        if hq_in_tx:
            try:
                hq_conn.cursor().execute("ROLLBACK")
            except Exception:
                pass
        if hq_prepared:
            try:
                hq_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_hq,))
            except Exception:
                pass
        if b_in_tx:
            try:
                b_conn.cursor().execute("ROLLBACK")
            except Exception:
                pass
        if b_prepared:
            try:
                b_conn.cursor().execute("ROLLBACK PREPARED %s", (gid_branch,))
            except Exception:
                pass
        raise
    finally:
        b_conn.close()
        hq_conn.close()
