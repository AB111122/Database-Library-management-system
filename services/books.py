"""Book catalog (replicated from HQ) and physical copies (horizontally fragmented by branch) service."""

import time
import psycopg2

from db import (
    BRANCH_NODES,
    NODES,
    branch_id_to_node,
    execute_sql,
    get_conn,
    log_audit,
    query_all,
    query_one,
    serialize_row,
)


def list_catalog(search: str | None = None, category: str | None = None) -> list[dict]:
    """List global book catalog from HQ with per-branch copy availability via FDW."""
    conditions = []
    params = []
    if search:
        like = f"%{search.strip()}%"
        conditions.append("(bc.isbn ILIKE %s OR bc.title ILIKE %s OR bc.author ILIKE %s OR bc.publisher ILIKE %s)")
        params.extend([like, like, like, like])
    if category and category.lower() != "all":
        conditions.append("bc.category = %s")
        params.append(category.strip())

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = f"""
        SELECT
            bc.isbn,
            bc.title,
            bc.author,
            bc.category,
            bc.publisher,
            bc.publish_year,
            COUNT(c.copy_id) AS total_copies,
            COUNT(c.copy_id) FILTER (WHERE c.status = 'available') AS available_copies,
            COUNT(c.copy_id) FILTER (WHERE c.branch_id = 1 AND c.status = 'available') AS khi_available,
            COUNT(c.copy_id) FILTER (WHERE c.branch_id = 1) AS khi_total,
            COUNT(c.copy_id) FILTER (WHERE c.branch_id = 2 AND c.status = 'available') AS lhr_available,
            COUNT(c.copy_id) FILTER (WHERE c.branch_id = 2) AS lhr_total,
            COUNT(c.copy_id) FILTER (WHERE c.branch_id = 3 AND c.status = 'available') AS isb_available,
            COUNT(c.copy_id) FILTER (WHERE c.branch_id = 3) AS isb_total
        FROM book_catalog bc
        LEFT JOIN all_book_copies c ON c.isbn = bc.isbn
        {where_clause}
        GROUP BY bc.isbn, bc.title, bc.author, bc.category, bc.publisher, bc.publish_year
        ORDER BY bc.title ASC
    """
    return query_all("hq_db", sql, params or None)


def get_book(isbn: str) -> dict | None:
    return query_one(
        "hq_db",
        "SELECT isbn, title, author, category, publisher, publish_year FROM book_catalog WHERE isbn = %s",
        (isbn,),
    )


def create_book(data: dict) -> dict:
    """Insert a new book into HQ book_catalog (automatically replicated to all 3 branches)."""
    isbn = (data.get("isbn") or "").strip()
    title = (data.get("title") or "").strip()
    author = (data.get("author") or "").strip()
    category = (data.get("category") or "").strip()
    publisher = (data.get("publisher") or "").strip()
    publish_year = data.get("publish_year")

    if not all([isbn, title, author, category, publisher]) or publish_year is None:
        raise ValueError("All fields (isbn, title, author, category, publisher, publish_year) are required.")

    try:
        publish_year = int(publish_year)
    except (TypeError, ValueError):
        raise ValueError("publish_year must be an integer.")

    if not (1450 <= publish_year <= 2100):
        raise ValueError("publish_year must be between 1450 and 2100.")

    with get_conn("hq_db") as conn:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    """
                    INSERT INTO book_catalog (isbn, title, author, category, publisher, publish_year)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (isbn, title, author, category, publisher, publish_year),
                )
            except psycopg2.errors.UniqueViolation:
                raise ValueError(f"Book with ISBN '{isbn}' already exists in catalog.")
            log_audit("hq_db", "CATALOG_ADD", f"Added book '{title}' (ISBN {isbn}) on HQ; replicating to branches.", cur=cur)

    return {
        "isbn": isbn,
        "title": title,
        "author": author,
        "category": category,
        "publisher": publisher,
        "publish_year": publish_year,
        "written_node": "hq_db",
        "replicated_to": BRANCH_NODES,
    }


def update_book(isbn: str, data: dict) -> dict:
    """Update a book on HQ book_catalog (propagates via logical replication)."""
    existing = get_book(isbn)
    if not existing:
        raise LookupError(f"Book with ISBN '{isbn}' not found.")

    title = (data.get("title") if data.get("title") is not None else existing["title"]).strip()
    author = (data.get("author") if data.get("author") is not None else existing["author"]).strip()
    category = (data.get("category") if data.get("category") is not None else existing["category"]).strip()
    publisher = (data.get("publisher") if data.get("publisher") is not None else existing["publisher"]).strip()
    publish_year = data.get("publish_year") if data.get("publish_year") is not None else existing["publish_year"]

    if not all([title, author, category, publisher]):
        raise ValueError("title, author, category, and publisher cannot be empty.")
    try:
        publish_year = int(publish_year)
    except (TypeError, ValueError):
        raise ValueError("publish_year must be an integer.")
    if not (1450 <= publish_year <= 2100):
        raise ValueError("publish_year must be between 1450 and 2100.")

    with get_conn("hq_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE book_catalog
                SET title = %s, author = %s, category = %s, publisher = %s, publish_year = %s
                WHERE isbn = %s
                """,
                (title, author, category, publisher, publish_year, isbn),
            )
            log_audit("hq_db", "CATALOG_UPDATE", f"Updated book '{title}' (ISBN {isbn}) on HQ.", cur=cur)

    return get_book(isbn)


def delete_book(isbn: str) -> dict:
    """Delete a book from HQ book_catalog if no physical copies exist across any branch."""
    existing = get_book(isbn)
    if not existing:
        raise LookupError(f"Book with ISBN '{isbn}' not found.")

    copy_check = query_one("hq_db", "SELECT COUNT(*) AS cnt FROM all_book_copies WHERE isbn = %s", (isbn,))
    if copy_check and copy_check["cnt"] > 0:
        raise RuntimeError(
            f"Cannot delete '{existing['title']}' ({isbn}): {copy_check['cnt']} physical copy/copies exist across branches."
        )

    with get_conn("hq_db") as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM book_catalog WHERE isbn = %s", (isbn,))
            log_audit("hq_db", "CATALOG_DELETE", f"Deleted book '{existing['title']}' (ISBN {isbn}) from HQ.", cur=cur)

    return {"deleted": True, "isbn": isbn, "title": existing["title"]}


def list_copies(branch_id: int | None = None, isbn: str | None = None, status: str | None = None) -> list[dict]:
    """List physical book copies. Routes directly to the owning branch node if branch_id is specified."""
    conditions = []
    params = []

    if isbn:
        conditions.append("c.isbn = %s")
        params.append(isbn.strip())
    if status and status.lower() != "all":
        conditions.append("c.status = %s")
        params.append(status.strip())

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    if branch_id is not None:
        node = branch_id_to_node(branch_id)
        sql = f"""
            SELECT
                c.copy_id,
                c.isbn,
                bc.title,
                bc.author,
                bc.category,
                c.branch_id,
                b.branch_name,
                b.city,
                c.status,
                c.shelf_location,
                %s::TEXT AS source_node
            FROM book_copies c
            JOIN book_catalog bc ON bc.isbn = c.isbn
            JOIN branches b ON b.branch_id = c.branch_id
            {where_clause}
            ORDER BY c.copy_id ASC
        """
        return query_all(node, sql, [node] + params)

    sql = f"""
        SELECT
            c.copy_id,
            c.isbn,
            bc.title,
            bc.author,
            bc.category,
            c.branch_id,
            b.branch_name,
            b.city,
            c.status,
            c.shelf_location,
            c.source_node
        FROM all_book_copies c
        JOIN book_catalog bc ON bc.isbn = c.isbn
        JOIN branches b ON b.branch_id = c.branch_id
        {where_clause}
        ORDER BY c.branch_id ASC, c.copy_id ASC
    """
    return query_all("hq_db", sql, params or None)


def add_copy(data: dict) -> dict:
    """Add a physical book copy directly to its branch's horizontal fragment."""
    isbn = (data.get("isbn") or "").strip()
    branch_id = data.get("branch_id")
    shelf_location = (data.get("shelf_location") or "").strip()
    status = (data.get("status") or "available").strip().lower()

    if not isbn or branch_id is None or not shelf_location:
        raise ValueError("isbn, branch_id, and shelf_location are required.")
    if status not in ("available", "borrowed", "lost"):
        raise ValueError("status must be 'available', 'borrowed', or 'lost'.")

    node = branch_id_to_node(branch_id)
    bid = int(branch_id)

    # Ensure book exists on branch replica (wait briefly if just added on HQ)
    exists = query_one(node, "SELECT isbn, title FROM book_catalog WHERE isbn = %s", (isbn,))
    if not exists:
        raise LookupError(f"ISBN '{isbn}' not found on {node}. Ensure it exists in HQ catalog and replication is active.")

    with get_conn(node) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO book_copies (isbn, branch_id, status, shelf_location)
                VALUES (%s, %s, %s, %s)
                RETURNING copy_id, isbn, branch_id, status, shelf_location
                """,
                (isbn, bid, status, shelf_location),
            )
            row = cur.fetchone()
            log_audit(
                node,
                "COPY_ADD",
                f"Added copy #{row[0]} of ISBN {isbn} at {node} (shelf {shelf_location}).",
                cur=cur,
            )

    return {
        "copy_id": row[0],
        "isbn": row[1],
        "title": exists["title"],
        "branch_id": row[2],
        "status": row[3],
        "shelf_location": row[4],
        "stored_on_node": node,
    }


def cross_branch_search(query_str: str = "", isbn: str | None = None, from_branch_id: int = 1) -> dict:
    """Execute a distributed availability search directly from a branch node via FDW (v_network_book_copies)."""
    origin_node = branch_id_to_node(from_branch_id)
    t0 = time.perf_counter()

    conditions = []
    params = []
    if isbn:
        conditions.append("bc.isbn = %s")
        params.append(isbn.strip())
    elif query_str:
        like = f"%{query_str.strip()}%"
        conditions.append("(bc.isbn ILIKE %s OR bc.title ILIKE %s OR bc.author ILIKE %s)")
        params.extend([like, like, like])

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    sql = f"""
        SELECT
            bc.isbn,
            bc.title,
            bc.author,
            bc.category,
            b.branch_id,
            b.branch_name,
            b.city,
            nc.source_node,
            COUNT(nc.copy_id) AS total_copies,
            COUNT(nc.copy_id) FILTER (WHERE nc.status = 'available') AS available_copies,
            COALESCE(
                ARRAY_AGG(nc.copy_id ORDER BY nc.copy_id) FILTER (WHERE nc.status = 'available'),
                ARRAY[]::BIGINT[]
            ) AS available_copy_ids,
            COALESCE(
                ARRAY_AGG(nc.shelf_location ORDER BY nc.copy_id) FILTER (WHERE nc.status = 'available'),
                ARRAY[]::VARCHAR[]
            ) AS available_shelves
        FROM v_network_book_copies nc
        JOIN book_catalog bc ON bc.isbn = nc.isbn
        JOIN branches b ON b.branch_id = nc.branch_id
        {where_clause}
        GROUP BY bc.isbn, bc.title, bc.author, bc.category, b.branch_id, b.branch_name, b.city, nc.source_node
        ORDER BY bc.title ASC, b.branch_id ASC
    """
    rows = query_all(origin_node, sql, params or None)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    return {
        "executed_on_node": origin_node,
        "nodes_touched": BRANCH_NODES,
        "execution_ms": elapsed_ms,
        "query": isbn or query_str,
        "results": rows,
    }


def list_categories() -> list[str]:
    rows = query_all("hq_db", "SELECT DISTINCT category FROM book_catalog ORDER BY category ASC")
    return [r["category"] for r in rows]


def check_book_on_all_nodes(isbn: str) -> dict:
    """Check whether a given ISBN is present on HQ and each branch replica (for live replication demo)."""
    status = {}
    for node in ["hq_db"] + BRANCH_NODES:
        row = query_one(node, "SELECT isbn, title, author, category, publish_year FROM book_catalog WHERE isbn = %s", (isbn,))
        status[node] = {
            "present": row is not None,
            "node_label": NODES[node]["label"],
            "row": row,
        }
    return status
