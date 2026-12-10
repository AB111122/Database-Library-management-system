"""DBA Console service: fragmentation map, logical replication monitoring, consistency checker,
preset distributed queries, and prepared transaction (2PC) inspection/resolution.
"""

import time
from datetime import datetime, timezone

from db import ALL_NODES, BRANCH_NODES, NODES, get_raw_conn, query_all, query_one
from services.borrow import get_simulate_failure


def get_fragments_overview() -> dict:
    """Return fragment_map rows plus live per-node table row counts and fragmentation predicates."""
    fragment_map = query_all(
        "hq_db",
        "SELECT fragment_name, table_name, fragment_type, predicate_or_columns, allocated_node, description FROM fragment_map ORDER BY table_name, allocated_node",
    )

    node_counts = {}
    for node in ALL_NODES:
        if node == "hq_db":
            counts = query_one(
                "hq_db",
                """
                SELECT
                    (SELECT COUNT(*) FROM branches) AS branches,
                    (SELECT COUNT(*) FROM book_catalog) AS book_catalog,
                    (SELECT COUNT(*) FROM member_private) AS member_private,
                    (SELECT COUNT(*) FROM audit_log) AS audit_log
                """,
            )
            node_counts[node] = {
                "label": NODES[node]["label"],
                "role": "hq",
                "port": NODES[node]["port"],
                "tables": counts,
            }
        else:
            counts = query_one(
                node,
                """
                SELECT
                    (SELECT COUNT(*) FROM branches) AS branches,
                    (SELECT COUNT(*) FROM book_catalog) AS book_catalog,
                    (SELECT COUNT(*) FROM book_copies) AS book_copies,
                    (SELECT COUNT(*) FROM member_core) AS member_core,
                    (SELECT COUNT(*) FROM borrowings) AS borrowings,
                    (SELECT COUNT(*) FROM audit_log) AS audit_log
                """,
            )
            node_counts[node] = {
                "label": NODES[node]["label"],
                "role": "branch",
                "branch_id": NODES[node]["branch_id"],
                "port": NODES[node]["port"],
                "tables": counts,
            }

    # Build table-centric summary for the visual fragmentation diagram
    table_matrix = [
        {
            "table": "branches",
            "strategy": "Replicated (Global Master -> Read-Only Branches)",
            "type": "replicated",
            "nodes": {n: node_counts[n]["tables"]["branches"] for n in ALL_NODES},
            "rule": "Master writes on hq_db; logical publication hq_catalog_pub replicates to all branches.",
        },
        {
            "table": "book_catalog",
            "strategy": "Replicated (Global Master -> Read-Only Branches)",
            "type": "replicated",
            "nodes": {n: node_counts[n]["tables"]["book_catalog"] for n in ALL_NODES},
            "rule": "Master writes on hq_db; logical publication hq_catalog_pub replicates to all branches.",
        },
        {
            "table": "member_private",
            "strategy": "Vertical Fragment #2 (PII isolated at HQ)",
            "type": "vertical",
            "nodes": {"hq_db": node_counts["hq_db"]["tables"]["member_private"], "khi_db": None, "lhr_db": None, "isb_db": None},
            "rule": "Columns (member_id, email, phone, address, cnic) stored exclusively on hq_db.",
        },
        {
            "table": "member_core",
            "strategy": "Vertical Fragment #1 + Horizontal by home_branch_id",
            "type": "horizontal",
            "nodes": {
                "hq_db": None,
                "khi_db": node_counts["khi_db"]["tables"]["member_core"],
                "lhr_db": node_counts["lhr_db"]["tables"]["member_core"],
                "isb_db": node_counts["isb_db"]["tables"]["member_core"],
            },
            "rule": "CHECK (home_branch_id = 1 | 2 | 3) enforces strict branch locality.",
        },
        {
            "table": "book_copies",
            "strategy": "Horizontal Fragment by branch_id",
            "type": "horizontal",
            "nodes": {
                "hq_db": None,
                "khi_db": node_counts["khi_db"]["tables"]["book_copies"],
                "lhr_db": node_counts["lhr_db"]["tables"]["book_copies"],
                "isb_db": node_counts["isb_db"]["tables"]["book_copies"],
            },
            "rule": "CHECK (branch_id = 1 | 2 | 3); copy_id = branch_id * 1,000,000 + seq.",
        },
        {
            "table": "borrowings",
            "strategy": "Horizontal Fragment by copy_branch_id",
            "type": "horizontal",
            "nodes": {
                "hq_db": None,
                "khi_db": node_counts["khi_db"]["tables"]["borrowings"],
                "lhr_db": node_counts["lhr_db"]["tables"]["borrowings"],
                "isb_db": node_counts["isb_db"]["tables"]["borrowings"],
            },
            "rule": "Stored at branch owning the COPY: CHECK (copy_branch_id = 1 | 2 | 3).",
        },
    ]

    return {
        "fragment_map": fragment_map,
        "node_counts": node_counts,
        "table_matrix": table_matrix,
    }


def get_replication_status() -> dict:
    """Read pg_stat_replication on HQ and pg_stat_subscription on each branch."""
    publications = query_all(
        "hq_db",
        """
        SELECT p.pubname, ARRAY_AGG(pt.tablename ORDER BY pt.tablename) AS tables
        FROM pg_publication p
        LEFT JOIN pg_publication_tables pt ON pt.pubname = p.pubname
        GROUP BY p.pubname
        """,
    )

    senders = query_all(
        "hq_db",
        """
        SELECT
            pid,
            usename,
            application_name,
            client_addr::TEXT AS client_addr,
            state,
            sync_state,
            sent_lsn::TEXT AS sent_lsn,
            write_lsn::TEXT AS write_lsn,
            flush_lsn::TEXT AS flush_lsn,
            replay_lsn::TEXT AS replay_lsn,
            COALESCE(pg_wal_lsn_diff(sent_lsn, replay_lsn), 0)::BIGINT AS lag_bytes,
            write_lag::TEXT AS write_lag,
            flush_lag::TEXT AS flush_lag,
            replay_lag::TEXT AS replay_lag
        FROM pg_stat_replication
        ORDER BY application_name
        """,
    )

    hq_counts = query_one(
        "hq_db",
        "SELECT (SELECT COUNT(*) FROM branches) AS branches, (SELECT COUNT(*) FROM book_catalog) AS book_catalog",
    )

    branches = []
    active_subs = 0
    for bnode in BRANCH_NODES:
        sub_stats = query_all(
            bnode,
            """
            SELECT
                s.subname,
                s.subenabled,
                ss.pid,
                ss.received_lsn::TEXT AS received_lsn,
                ss.latest_end_lsn::TEXT AS latest_end_lsn,
                ss.last_msg_send_time,
                ss.last_msg_receipt_time
            FROM pg_subscription s
            LEFT JOIN pg_stat_subscription ss ON ss.subid = s.oid AND ss.relid IS NULL
            ORDER BY s.subname
            """,
        )
        rel_states = query_all(
            bnode,
            """
            SELECT c.relname AS table_name, sr.srsubstate AS state_code
            FROM pg_subscription_rel sr
            JOIN pg_class c ON c.oid = sr.srrelid
            ORDER BY c.relname
            """,
        )
        b_counts = query_one(
            bnode,
            "SELECT (SELECT COUNT(*) FROM branches) AS branches, (SELECT COUNT(*) FROM book_catalog) AS book_catalog",
        )
        is_active = any(s.get("pid") is not None for s in sub_stats)
        if is_active:
            active_subs += 1

        sender_match = next(
            (s for s in senders if s.get("application_name") == NODES[bnode]["sub_name"]),
            None,
        )

        branches.append({
            "node": bnode,
            "label": NODES[bnode]["label"],
            "sub_name": NODES[bnode]["sub_name"],
            "active": is_active,
            "subscriptions": sub_stats,
            "table_sync_states": rel_states,
            "sender_stats": sender_match,
            "lag_bytes": sender_match["lag_bytes"] if sender_match else None,
            "counts": b_counts,
            "in_sync": (
                b_counts["branches"] == hq_counts["branches"]
                and b_counts["book_catalog"] == hq_counts["book_catalog"]
            ),
        })

    return {
        "mode": "logical_replication" if active_subs == len(BRANCH_NODES) else "degraded",
        "publications": publications,
        "hq_counts": hq_counts,
        "hq_senders": senders,
        "branches": branches,
    }


def _table_checksum(node: str, table: str) -> dict:
    if table == "branches":
        sql = """
            SELECT
                COUNT(*)::INT AS row_count,
                COALESCE(
                    md5(string_agg(
                        concat_ws('|', branch_id, branch_name, city, address, phone),
                        E'\\n' ORDER BY branch_id
                    )),
                    md5('')
                ) AS checksum
            FROM branches
        """
    elif table == "book_catalog":
        sql = """
            SELECT
                COUNT(*)::INT AS row_count,
                COALESCE(
                    md5(string_agg(
                        concat_ws('|', isbn, title, author, category, publisher, publish_year),
                        E'\\n' ORDER BY isbn
                    )),
                    md5('')
                ) AS checksum
            FROM book_catalog
        """
    else:
        raise ValueError(f"Unsupported checksum table: {table}")
    return query_one(node, sql)


def run_consistency_checks() -> dict:
    """Run comprehensive distributed consistency checks across all 4 nodes."""
    checks = []

    # 1 & 2. Replicated table checksum & row-count verification (branches & book_catalog)
    for table in ("branches", "book_catalog"):
        hq_sig = _table_checksum("hq_db", table)
        mismatches = []
        details_per_node = {"hq_db": hq_sig}
        for bnode in BRANCH_NODES:
            b_sig = _table_checksum(bnode, table)
            details_per_node[bnode] = b_sig
            if b_sig["row_count"] != hq_sig["row_count"] or b_sig["checksum"] != hq_sig["checksum"]:
                mismatches.append(f"{bnode} (count={b_sig['row_count']}, md5={b_sig['checksum'][:8]})")

        passed = len(mismatches) == 0
        checks.append({
            "id": f"rep_{table}",
            "category": "Replication",
            "name": f"Replicated Table Sync: {table}",
            "status": "PASS" if passed else "FAIL",
            "summary": (
                f"All 4 nodes match ({hq_sig['row_count']} rows, MD5 {hq_sig['checksum'][:12]}...)"
                if passed
                else f"Mismatch vs HQ ({hq_sig['row_count']} rows, {hq_sig['checksum'][:8]}): {', '.join(mismatches)}"
            ),
            "details": details_per_node,
        })

    # 3, 4, 5. Horizontal fragmentation predicate checks on every branch
    frag_specs = [
        ("book_copies", "branch_id", "Horizontal Fragment Placement: book_copies"),
        ("member_core", "home_branch_id", "Horizontal Fragment Placement: member_core"),
        ("borrowings", "copy_branch_id", "Horizontal Fragment Placement: borrowings"),
    ]
    for table, col, label in frag_specs:
        violations = []
        per_branch = {}
        for bnode in BRANCH_NODES:
            bid = NODES[bnode]["branch_id"]
            res = query_one(bnode, f"SELECT COUNT(*) AS wrong, (SELECT COUNT(*) FROM {table}) AS total FROM {table} WHERE {col} <> %s", (bid,))
            per_branch[bnode] = {"expected_branch_id": bid, "total_rows": res["total"], "wrong_branch_rows": res["wrong"]}
            if res["wrong"] > 0:
                violations.append(f"{bnode}: {res['wrong']} misplaced rows")
        passed = len(violations) == 0
        checks.append({
            "id": f"frag_{table}",
            "category": "Horizontal Fragmentation",
            "name": label,
            "status": "PASS" if passed else "FAIL",
            "summary": (
                f"0 misplaced rows across khi_db, lhr_db, isb_db (CHECK constraints enforced)."
                if passed
                else "; ".join(violations)
            ),
            "details": per_branch,
        })

    # 6. FDW Reconstruction Union Completeness (SUM of branch counts == HQ FDW view count)
    union_specs = [
        ("book_copies", "all_book_copies"),
        ("member_core", "all_member_core"),
        ("borrowings", "all_borrowings"),
    ]
    union_mismatches = []
    union_details = {}
    for table, view in union_specs:
        branch_sum = 0
        for bnode in BRANCH_NODES:
            branch_sum += query_one(bnode, f"SELECT COUNT(*) AS cnt FROM {table}")["cnt"]
        hq_union_cnt = query_one("hq_db", f"SELECT COUNT(*) AS cnt FROM {view}")["cnt"]
        union_details[view] = {"branch_sum": branch_sum, "hq_fdw_union": hq_union_cnt}
        if branch_sum != hq_union_cnt:
            union_mismatches.append(f"{view}: sum={branch_sum} vs union={hq_union_cnt}")

    checks.append({
        "id": "fdw_union_reconstruction",
        "category": "Distributed Reconstruction",
        "name": "FDW Union Completeness (Branches Sum == HQ Views)",
        "status": "PASS" if not union_mismatches else "FAIL",
        "summary": (
            f"All 3 global union views match branch fragment totals exactly "
            f"(copies={union_details['all_book_copies']['hq_fdw_union']}, "
            f"members={union_details['all_member_core']['hq_fdw_union']}, "
            f"borrowings={union_details['all_borrowings']['hq_fdw_union']})."
            if not union_mismatches
            else "; ".join(union_mismatches)
        ),
        "details": union_details,
    })

    # 7. Vertical Fragmentation Completeness (member_core <-> member_private 1:1 bijection)
    vert = query_one(
        "hq_db",
        """
        SELECT
            (SELECT COUNT(*) FROM all_member_core) AS core_count,
            (SELECT COUNT(*) FROM member_private) AS private_count,
            (SELECT COUNT(*) FROM all_member_core mc LEFT JOIN member_private mp ON mp.member_id = mc.member_id WHERE mp.member_id IS NULL) AS missing_private,
            (SELECT COUNT(*) FROM member_private mp LEFT JOIN all_member_core mc ON mc.member_id = mp.member_id WHERE mc.member_id IS NULL) AS orphan_private
        """,
    )
    vert_ok = vert["missing_private"] == 0 and vert["orphan_private"] == 0 and vert["core_count"] == vert["private_count"]
    checks.append({
        "id": "vertical_member_integrity",
        "category": "Vertical Fragmentation",
        "name": "Member Vertical Fragment Alignment (member_core <-> member_private)",
        "status": "PASS" if vert_ok else "FAIL",
        "summary": (
            f"1:1 alignment verified across {vert['core_count']} members (0 missing private rows, 0 orphan HQ rows)."
            if vert_ok
            else f"Misalignment detected: missing_private={vert['missing_private']}, orphan_private={vert['orphan_private']}."
        ),
        "details": vert,
    })

    # 8. Cross-branch Borrowing Referential Integrity
    xref = query_one(
        "hq_db",
        """
        SELECT COUNT(*) AS orphan_borrowings
        FROM all_borrowings br
        LEFT JOIN all_member_core mc
          ON mc.member_id = br.member_id AND mc.home_branch_id = br.member_branch_id
        WHERE mc.member_id IS NULL
        """,
    )
    xref_ok = xref["orphan_borrowings"] == 0
    checks.append({
        "id": "cross_branch_ref_integrity",
        "category": "Referential Integrity",
        "name": "Cross-Branch Member Reference Integrity",
        "status": "PASS" if xref_ok else "FAIL",
        "summary": (
            "Every borrowing references a valid member_id on its declared member_branch_id."
            if xref_ok
            else f"{xref['orphan_borrowings']} borrowing(s) reference missing or mismatched members."
        ),
        "details": xref,
    })

    # 9. Copy Status vs Active Borrowing Consistency
    status_chk = query_one(
        "hq_db",
        """
        SELECT
            (SELECT COUNT(*) FROM all_borrowings br JOIN all_book_copies c ON c.copy_id = br.copy_id
             WHERE br.return_date IS NULL AND c.status <> 'borrowed') AS active_loan_copy_not_borrowed,
            (SELECT COUNT(*) FROM all_book_copies c
             WHERE c.status = 'borrowed'
               AND NOT EXISTS (SELECT 1 FROM all_borrowings br WHERE br.copy_id = c.copy_id AND br.return_date IS NULL)) AS borrowed_copy_without_active_loan
        """,
    )
    status_ok = status_chk["active_loan_copy_not_borrowed"] == 0 and status_chk["borrowed_copy_without_active_loan"] == 0
    checks.append({
        "id": "copy_loan_state_consistency",
        "category": "Transactional Consistency",
        "name": "Copy Status <-> Active Borrowing Consistency",
        "status": "PASS" if status_ok else "FAIL",
        "summary": (
            "All active borrowings match copies marked 'borrowed' and vice versa."
            if status_ok
            else f"State mismatch: {status_chk}"
        ),
        "details": status_chk,
    })

    # 10. Dangling 2PC Prepared Transactions
    xacts = get_prepared_xacts()
    xact_ok = len(xacts) == 0
    checks.append({
        "id": "prepared_xacts_clean",
        "category": "Two-Phase Commit",
        "name": "No Dangling Prepared Transactions (pg_prepared_xacts)",
        "status": "PASS" if xact_ok else "FAIL",
        "summary": (
            "0 in-doubt prepared transactions across all 4 nodes."
            if xact_ok
            else f"{len(xacts)} dangling prepared transaction(s) require DBA resolution."
        ),
        "details": {"count": len(xacts), "xacts": xacts},
    })

    passed_count = sum(1 for c in checks if c["status"] == "PASS")
    failed_count = len(checks) - passed_count

    return {
        "overall_status": "PASS" if failed_count == 0 else "FAIL",
        "passed": passed_count,
        "failed": failed_count,
        "total": len(checks),
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
    }


def get_prepared_xacts() -> list[dict]:
    """Inspect pg_prepared_xacts across all 4 PostgreSQL nodes."""
    all_xacts = []
    for node in ALL_NODES:
        rows = query_all(
            node,
            "SELECT gid, prepared, owner, database FROM pg_prepared_xacts ORDER BY prepared DESC",
        )
        for r in rows:
            all_xacts.append({
                "node": node,
                "node_label": NODES[node]["label"],
                **r,
            })
    return all_xacts


def resolve_prepared_xact(node_name: str, gid: str, action: str) -> dict:
    """Resolve a dangling prepared transaction via COMMIT PREPARED or ROLLBACK PREPARED."""
    if node_name not in NODES:
        raise ValueError(f"Unknown node: {node_name}")
    action = (action or "").strip().lower()
    if action not in ("commit", "rollback"):
        raise ValueError("action must be 'commit' or 'rollback'.")
    gid = (gid or "").strip()
    if not gid:
        raise ValueError("gid is required.")

    conn = get_raw_conn(node_name, autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_prepared_xacts WHERE gid = %s", (gid,))
            if not cur.fetchone():
                raise LookupError(f"Prepared transaction '{gid}' not found on {node_name}.")
            if action == "commit":
                cur.execute("COMMIT PREPARED %s", (gid,))
            else:
                cur.execute("ROLLBACK PREPARED %s", (gid,))
    finally:
        conn.close()

    return {"resolved": True, "node": node_name, "gid": gid, "action": action}


DISTRIBUTED_QUERY_PRESETS = {
    "reconstruct_members": {
        "key": "reconstruct_members",
        "title": "Vertical + Horizontal Member Reconstruction (All 4 Nodes)",
        "description": "Unions member_core from khi_db, lhr_db, isb_db and joins with HQ member_private on member_id.",
        "executed_on": "hq_db",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
        "sql": """SELECT member_id, full_name, branch_name, email, cnic, core_node, private_node
FROM all_members
ORDER BY member_id
LIMIT 15""",
    },
    "branch_fdw_availability": {
        "key": "branch_fdw_availability",
        "title": "Cross-Branch Availability Query Executed from Karachi (khi_db -> lhr_db, isb_db)",
        "description": "Executes directly on khi_db using branch-level FDW servers (lhr_srv, isb_srv) without going through HQ.",
        "executed_on": "khi_db",
        "nodes_touched": ["khi_db", "lhr_db", "isb_db"],
        "sql": """SELECT bc.isbn, bc.title, b.branch_name, nc.source_node,
       COUNT(*) FILTER (WHERE nc.status = 'available') AS available_copies,
       COUNT(*) AS total_copies
FROM v_network_book_copies nc
JOIN book_catalog bc ON bc.isbn = nc.isbn
JOIN branches b ON b.branch_id = nc.branch_id
GROUP BY bc.isbn, bc.title, b.branch_name, nc.source_node
ORDER BY bc.title, b.branch_name
LIMIT 18""",
    },
    "cross_branch_loans": {
        "key": "cross_branch_loans",
        "title": "Cross-Branch Borrowings Across All Fragments",
        "description": "Finds all loans where a member borrowed a physical copy from a different city branch.",
        "executed_on": "hq_db",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
        "sql": """SELECT borrow_id, member_name, member_branch_name, title, copy_branch_name,
       borrow_date, due_date, effective_status, stored_on_node
FROM rpt_cross_branch_activity""",
    },
    "overdue_with_pii": {
        "key": "overdue_with_pii",
        "title": "Federated Overdue Fines with HQ Private Contact Info",
        "description": "Joins branch borrowing fragments with HQ vertical fragment member_private to alert overdue members.",
        "executed_on": "hq_db",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
        "sql": """SELECT borrow_id, member_name, member_email, member_phone, title,
       copy_branch_name, days_overdue, calculated_fine_rs, loan_state
FROM rpt_overdue_fines""",
    },
    "global_audit_stream": {
        "key": "global_audit_stream",
        "title": "Federated Audit Trail Across All 4 Nodes",
        "description": "Unions local audit_log tables from HQ, Karachi, Lahore, and Islamabad into one timeline.",
        "executed_on": "hq_db",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
        "sql": """SELECT id, node, action, details, created_at
FROM all_audit_log
ORDER BY created_at DESC
LIMIT 20""",
    },
}


def list_distributed_query_presets() -> list[dict]:
    return list(DISTRIBUTED_QUERY_PRESETS.values())


def run_distributed_query_preset(preset_key: str) -> dict:
    if preset_key not in DISTRIBUTED_QUERY_PRESETS:
        raise ValueError(f"Unknown preset '{preset_key}'.")
    preset = DISTRIBUTED_QUERY_PRESETS[preset_key]
    node = preset["executed_on"]

    t0 = time.perf_counter()
    rows = query_all(node, preset["sql"])
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    explain_rows = query_all(node, f"EXPLAIN (VERBOSE) {preset['sql']}")
    plan_lines = [r["QUERY PLAN"] for r in explain_rows]

    return {
        "preset": preset_key,
        "title": preset["title"],
        "description": preset["description"],
        "executed_on": node,
        "nodes_touched": preset["nodes_touched"],
        "sql": preset["sql"],
        "execution_ms": elapsed_ms,
        "row_count": len(rows),
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "foreign_scan_count": sum(1 for l in plan_lines if "Foreign Scan" in l),
        "explain_text": "\n".join(plan_lines),
    }


def get_dba_tx_state() -> dict:
    return {
        "simulate_failure": get_simulate_failure(),
        "prepared_xacts": get_prepared_xacts(),
    }
