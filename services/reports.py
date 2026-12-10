"""Centralized distributed reporting service, EXPLAIN (VERBOSE) planner, and Dashboard analytics."""

import time

from db import ALL_NODES, check_node_health, query_all, query_one

REPORTS = {
    "branch_inventory": {
        "key": "branch_inventory",
        "title": "1. Books & Copies per Branch",
        "description": "Inventory distribution and availability counts aggregated across Karachi, Lahore, and Islamabad via HQ FDW view all_book_copies.",
        "view": "rpt_branch_inventory",
        "sql": "SELECT * FROM rpt_branch_inventory",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
    },
    "active_borrowings": {
        "key": "active_borrowings",
        "title": "2. Active Borrowings (All Branches)",
        "description": "Currently checked-out loans across all 3 branch nodes joined with HQ catalog and member fragments.",
        "view": "rpt_active_borrowings",
        "sql": "SELECT * FROM rpt_active_borrowings",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
    },
    "overdue_fines": {
        "key": "overdue_fines",
        "title": "3. Overdue Borrowings & Fines (Rs 10/day)",
        "description": "Overdue and late-returned borrowings with automatically calculated Rs 10/day fines and member contact PII from HQ member_private.",
        "view": "rpt_overdue_fines",
        "sql": "SELECT * FROM rpt_overdue_fines",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
    },
    "most_borrowed": {
        "key": "most_borrowed",
        "title": "4. Most Borrowed Books Overall",
        "description": "Popularity ranking across the entire distributed library network including total, active, and cross-branch loans.",
        "view": "rpt_most_borrowed_books",
        "sql": "SELECT * FROM rpt_most_borrowed_books",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
    },
    "members_top_borrowers": {
        "key": "members_top_borrowers",
        "title": "5. Members per Branch & Top Borrowers",
        "description": "Member counts per branch alongside top borrowers reconstructed from horizontal member_core and HQ vertical member_private.",
        "view": "rpt_members_top_borrowers",
        "sql": "SELECT * FROM rpt_members_top_borrowers",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
    },
    "cross_branch": {
        "key": "cross_branch",
        "title": "6. Cross-Branch Borrowing Activity",
        "description": "All inter-branch loans where member_branch_id <> copy_branch_id (coordinated via Two-Phase Commit).",
        "view": "rpt_cross_branch_activity",
        "sql": "SELECT * FROM rpt_cross_branch_activity",
        "nodes_touched": ["hq_db", "khi_db", "lhr_db", "isb_db"],
    },
}


def list_report_definitions() -> list[dict]:
    return list(REPORTS.values())


def run_report(report_key: str) -> dict:
    if report_key not in REPORTS:
        raise ValueError(f"Unknown report '{report_key}'. Valid options: {', '.join(REPORTS.keys())}")
    meta = REPORTS[report_key]
    t0 = time.perf_counter()
    rows = query_all("hq_db", meta["sql"])
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    columns = list(rows[0].keys()) if rows else []

    extra = {}
    if report_key == "members_top_borrowers":
        extra["branch_summary"] = query_all(
            "hq_db",
            """
            SELECT b.branch_id, b.branch_name, b.city, COUNT(mc.member_id) AS member_count,
                   COUNT(mc.member_id) FILTER (WHERE mc.membership_status = 'active') AS active_members
            FROM branches b
            LEFT JOIN all_member_core mc ON mc.home_branch_id = b.branch_id
            GROUP BY b.branch_id, b.branch_name, b.city
            ORDER BY b.branch_id
            """,
        )

    return {
        "report": meta["key"],
        "title": meta["title"],
        "description": meta["description"],
        "view": meta["view"],
        "sql": meta["sql"],
        "nodes_touched": meta["nodes_touched"],
        "execution_ms": elapsed_ms,
        "row_count": len(rows),
        "columns": columns,
        "rows": rows,
        **extra,
    }


def explain_report(report_key: str) -> dict:
    if report_key not in REPORTS:
        raise ValueError(f"Unknown report '{report_key}'. Valid options: {', '.join(REPORTS.keys())}")
    meta = REPORTS[report_key]
    t0 = time.perf_counter()
    plan_rows = query_all("hq_db", f"EXPLAIN (VERBOSE) {meta['sql']}")
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    lines = [r["QUERY PLAN"] for r in plan_rows]
    foreign_scans = [line.strip() for line in lines if "Foreign Scan" in line or "Remote SQL" in line]
    return {
        "report": meta["key"],
        "title": meta["title"],
        "sql": f"EXPLAIN (VERBOSE) {meta['sql']}",
        "execution_ms": elapsed_ms,
        "plan_lines": lines,
        "plan_text": "\n".join(lines),
        "foreign_scan_count": sum(1 for l in lines if "Foreign Scan" in l),
        "foreign_scan_highlights": foreign_scans,
    }


def get_dashboard_summary() -> dict:
    """Gather global KPIs, chart datasets, node health, and recent distributed audit activity."""
    nodes = [check_node_health(n) for n in ALL_NODES]

    stats = query_one(
        "hq_db",
        """
        SELECT
            (SELECT COUNT(*) FROM book_catalog) AS total_books,
            (SELECT COUNT(*) FROM all_book_copies) AS total_copies,
            (SELECT COUNT(*) FROM all_book_copies WHERE status = 'available') AS available_copies,
            (SELECT COUNT(*) FROM all_book_copies WHERE status = 'borrowed') AS borrowed_copies,
            (SELECT COUNT(*) FROM all_book_copies WHERE status = 'lost') AS lost_copies,
            (SELECT COUNT(*) FROM all_member_core) AS total_members,
            (SELECT COUNT(*) FROM all_borrowings WHERE return_date IS NULL) AS active_loans,
            (SELECT COUNT(*) FROM all_borrowings WHERE return_date IS NULL AND due_date < CURRENT_DATE) AS overdue_loans,
            (SELECT COUNT(*) FROM all_borrowings WHERE member_branch_id <> copy_branch_id) AS cross_branch_loans
        """,
    )

    loans_per_branch = query_all(
        "hq_db",
        """
        SELECT
            b.branch_id,
            b.branch_name,
            b.city,
            COUNT(br.borrow_id) AS total_loans,
            COUNT(br.borrow_id) FILTER (WHERE br.return_date IS NULL) AS active_loans,
            COUNT(br.borrow_id) FILTER (WHERE br.member_branch_id <> br.copy_branch_id) AS cross_branch_loans
        FROM branches b
        LEFT JOIN all_borrowings br ON br.copy_branch_id = b.branch_id
        GROUP BY b.branch_id, b.branch_name, b.city
        ORDER BY b.branch_id
        """,
    )

    recent_activity = query_all(
        "hq_db",
        """
        SELECT id, node, action, details, created_at
        FROM all_audit_log
        ORDER BY created_at DESC
        LIMIT 15
        """,
    )

    return {
        "stats": stats,
        "nodes": nodes,
        "loans_per_branch": loans_per_branch,
        "copy_status": {
            "available": stats["available_copies"],
            "borrowed": stats["borrowed_copies"],
            "lost": stats["lost_copies"],
        },
        "recent_activity": recent_activity,
    }
