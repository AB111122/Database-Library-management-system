"""Database initialization, logical replication setup, FDW wiring, and seed data loader.

Usage:
    python setup.py          # Idempotent setup & seed
    python setup.py --reset  # Wipe existing data and re-seed cleanly
"""

import argparse
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import psycopg2

from db import ALL_NODES, BRANCH_NODES, NODES, get_raw_conn

BASE_DIR = Path(__file__).resolve().parent
SQL_HQ_DIR = BASE_DIR / "sql" / "hq"
SQL_BRANCH_DIR = BASE_DIR / "sql" / "branch"

# ============================================================================
# Seed Data Definitions
# ============================================================================

BRANCHES_SEED = [
    (1, "Karachi Central Library", "Karachi", "Shahrah-e-Faisal, Block 6 PECHS, Karachi", "+92-21-34521001"),
    (2, "Lahore Main Library", "Lahore", "Mall Road, Near Bagh-e-Jinnah, Lahore", "+92-42-35762002"),
    (3, "Islamabad National Library", "Islamabad", "Constitution Avenue, Sector G-5, Islamabad", "+92-51-9213003"),
]

BOOKS_SEED = [
    # Databases & Computer Science
    ("978-0-13-397077-7", "Fundamentals of Database Systems", "Ramez Elmasri & Shamkant Navathe", "Databases", "Pearson", 2016),
    ("978-0-07-802215-9", "Database System Concepts", "Abraham Silberschatz", "Databases", "McGraw-Hill", 2019),
    ("978-3-03-026253-2", "Principles of Distributed Database Systems", "M. Tamer Ozsu & Patrick Valduriez", "Databases", "Springer", 2020),
    ("978-1-44-937332-0", "Designing Data-Intensive Applications", "Martin Kleppmann", "Databases", "O'Reilly Media", 2017),
    ("978-0-26-204630-5", "Introduction to Algorithms", "Thomas H. Cormen", "Computer Science", "MIT Press", 2022),
    ("978-0-13-235088-4", "Clean Code", "Robert C. Martin", "Computer Science", "Prentice Hall", 2008),
    ("978-0-13-595705-9", "The Pragmatic Programmer", "David Thomas & Andrew Hunt", "Computer Science", "Addison-Wesley", 2019),
    ("978-0-13-468599-1", "Effective Java", "Joshua Bloch", "Computer Science", "Addison-Wesley", 2018),
    ("978-1-49-205635-5", "Fluent Python", "Luciano Ramalho", "Computer Science", "O'Reilly Media", 2022),
    ("978-0-13-359414-0", "Computer Networking: A Top-Down Approach", "James F. Kurose", "Computer Science", "Pearson", 2021),
    ("978-1-11-945633-9", "Operating System Concepts", "Abraham Silberschatz", "Computer Science", "Wiley", 2018),
    ("978-0-13-461099-3", "Artificial Intelligence: A Modern Approach", "Stuart Russell & Peter Norvig", "Computer Science", "Pearson", 2020),
    # Science
    ("978-0-55-338016-3", "A Brief History of Time", "Stephen Hawking", "Science", "Bantam Books", 1998),
    ("978-0-34-553943-4", "Cosmos", "Carl Sagan", "Science", "Ballantine Books", 2013),
    ("978-0-19-878860-7", "The Selfish Gene", "Richard Dawkins", "Science", "Oxford University Press", 2016),
    ("978-0-39-335137-8", "Astrophysics for People in a Hurry", "Neil deGrasse Tyson", "Science", "W. W. Norton", 2017),
    ("978-0-38-534994-9", "The Gene: An Intimate History", "Siddhartha Mukherjee", "Science", "Scribner", 2016),
    # History
    ("978-0-06-231609-7", "Sapiens: A Brief History of Humankind", "Yuval Noah Harari", "History", "Harper", 2015),
    ("978-0-39-331755-8", "Guns, Germs, and Steel", "Jared Diamond", "History", "W. W. Norton", 1999),
    ("978-1-10-197031-7", "The Silk Roads: A New History of the World", "Peter Frankopan", "History", "Vintage", 2017),
    ("978-0-19-547240-0", "Jinnah of Pakistan", "Stanley Wolpert", "History", "Oxford University Press", 1984),
    ("978-0-67-972020-1", "The Making of Pakistan", "K. K. Aziz", "History", "Sang-e-Meel", 2002),
    # Fiction & Literature
    ("978-0-45-152493-5", "1984", "George Orwell", "Fiction", "Signet Classics", 1949),
    ("978-0-06-112008-4", "To Kill a Mockingbird", "Harper Lee", "Fiction", "Harper Perennial", 2006),
    ("978-0-74-327356-5", "The Great Gatsby", "F. Scott Fitzgerald", "Fiction", "Scribner", 2004),
    ("978-0-44-117271-9", "Dune", "Frank Herbert", "Fiction", "Ace Books", 1990),
    ("978-1-59-448000-3", "The Kite Runner", "Khaled Hosseini", "Fiction", "Riverhead Books", 2003),
    ("978-0-15-601219-5", "The Little Prince", "Antoine de Saint-Exupery", "Literature", "Mariner Books", 2000),
    # Philosophy & Economics
    ("978-0-14-044933-4", "Meditations", "Marcus Aurelius", "Philosophy", "Penguin Classics", 2006),
    ("978-0-37-453355-7", "Thinking, Fast and Slow", "Daniel Kahneman", "Philosophy", "Farrar, Straus and Giroux", 2011),
]

MEMBER_NAMES = {
    1: [  # Karachi (20 members)
        "Ayesha Siddiqui", "Bilal Ahmed", "Zainab Farooq", "Hamza Tariq", "Fatima Qureshi",
        "Usman Sheikh", "Sana Javed", "Daniyal Mirza", "Hira Kamran", "Saad Mahmood",
        "Nadia Hussain", "Faisal Raza", "Marium Anwar", "Taha Zubair", "Areeba Saleem",
        "Kashif Iqbal", "Maham Khalid", "Omer Farooqui", "Rabia Nadeem", "Shayan Ali",
    ],
    2: [  # Lahore (20 members)
        "Ali Hassan", "Amna Butt", "Hassan Raza", "Zoya Malik", "Salman Chaudhry",
        "Hina Ashraf", "Umer Dar", "Kiran Gillani", "Muzammil Shah", "Noor Fatima",
        "Waqas Mehmood", "Sadia Akram", "Fahad Munir", "Mehwish Nawaz", "Rizwan Gondal",
        "Anam Sohail", "Junaid Bajwa", "Saba Tahir", "Adeel Cheema", "Laiba Aslam",
    ],
    3: [  # Islamabad (20 members)
        "Taimoor Khan", "Aiman Afridi", "Haris Janjua", "Eman Abbasi", "Shahzaib Khattak",
        "Mahnoor Kiyani", "Arsalan Yousafzai", "Nimra Gul", "Zeeshan Awan", "Bushra Bangash",
        "Kamran Durrani", "Fiza Mashwani", "Sarmad Qazi", "Hafsa Swati", "Yasir Niazi",
        "Aleena Marwat", "Noman Tanoli", "Rida Wazir", "Talha Orakzai", "Sumaira Kiani",
    ],
}

CITY_STREETS = {
    1: ["Clifton Block 4, Karachi", "Gulshan-e-Iqbal Block 13D, Karachi", "DHA Phase 6, Karachi", "PECHS Block 2, Karachi", "North Nazimabad Block H, Karachi"],
    2: ["Gulberg III, Lahore", "Model Town Block C, Lahore", "DHA Phase 5, Lahore", "Johar Town Block G, Lahore", "Garden Town, Lahore"],
    3: ["Sector F-7/2, Islamabad", "Sector G-11/3, Islamabad", "Sector E-11/4, Islamabad", "Sector F-10/1, Islamabad", "Sector I-8/3, Islamabad"],
}

CITY_CODES = {1: "42101", 2: "35202", 3: "61101"}
PHONE_PREFIX = {1: "0300", 2: "0321", 3: "0333"}


def wait_for_node(node_name: str, timeout: int = 60):
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            conn = get_raw_conn(node_name, autocommit=True)
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            conn.close()
            return
        except Exception as exc:
            last_err = exc
            time.sleep(1.5)
    raise RuntimeError(f"Timed out waiting for {node_name}: {last_err}")


def run_sql_file(node_name: str, path: Path, replacements: dict | None = None, autocommit: bool = False):
    sql = path.read_text(encoding="utf-8")
    if replacements:
        for k, v in replacements.items():
            sql = sql.replace(k, str(v))
    conn = get_raw_conn(node_name, autocommit=autocommit)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        if not autocommit:
            conn.commit()
    except Exception:
        if not autocommit:
            conn.rollback()
        raise
    finally:
        conn.close()


def get_peer_endpoint(node_name: str, local_pg: bool = False) -> tuple[str, int]:
    """Return (host, port) used by PostgreSQL nodes to connect to each other via FDW/replication."""
    cfg = NODES[node_name]
    if local_pg:
        return cfg["host"], cfg["port"]
    return cfg["docker_host"], 5432


def setup_branch_subscription(node_name: str, sub_name: str, retries: int = 5, local_pg: bool = False) -> bool:
    """Create logical replication subscription on a branch node with retries."""
    hq_host, hq_port = get_peer_endpoint("hq_db", local_pg=local_pg)
    sub_sql_template = (SQL_BRANCH_DIR / "02_subscription.sql").read_text(encoding="utf-8")
    sub_sql = (
        sub_sql_template.replace("{NODE_NAME}", node_name)
        .replace("{SUB_NAME}", sub_name)
        .replace("{HQ_HOST}", str(hq_host))
        .replace("{HQ_PORT}", str(hq_port))
    )

    for attempt in range(1, retries + 1):
        conn = get_raw_conn(node_name, autocommit=True)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_subscription WHERE subname = %s", (sub_name,))
                if cur.fetchone():
                    cur.execute(f"ALTER SUBSCRIPTION {sub_name} REFRESH PUBLICATION")
                    print(f"  [OK] Subscription {sub_name} already exists on {node_name} (refreshed).")
                    return True
                cur.execute(sub_sql)
                print(f"  [OK] Created logical subscription {sub_name} on {node_name}.")
                return True
        except Exception as exc:
            print(f"  [WARN] Subscription attempt {attempt}/{retries} on {node_name} failed: {exc}")
            time.sleep(2)
        finally:
            conn.close()
    return False


def wait_for_replication_sync(expected_branches: int, expected_books: int, timeout: int = 30) -> bool:
    """Poll branch nodes until logical replication delivers all master rows."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        all_synced = True
        for bnode in BRANCH_NODES:
            conn = get_raw_conn(bnode, autocommit=True)
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) FROM branches")
                    bc = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM book_catalog")
                    kc = cur.fetchone()[0]
                if bc < expected_branches or kc < expected_books:
                    all_synced = False
            finally:
                conn.close()
        if all_synced:
            return True
        time.sleep(0.5)
    return False


def reset_all_data():
    """Truncate operational data across all 4 nodes cleanly for a fresh seed."""
    print("[RESET] Clearing existing operational data across all 4 nodes...")
    for bnode in BRANCH_NODES:
        conn = get_raw_conn(bnode, autocommit=False)
        try:
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE borrowings, book_copies, member_core, audit_log RESTART IDENTITY CASCADE")
                cur.execute("ALTER SEQUENCE book_copies_seq RESTART WITH 1")
                cur.execute("ALTER SEQUENCE member_core_seq RESTART WITH 1")
                cur.execute("ALTER SEQUENCE borrowings_seq RESTART WITH 1")
            conn.commit()
        finally:
            conn.close()

    conn = get_raw_conn("hq_db", autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE member_private, audit_log, replication_queue RESTART IDENTITY CASCADE")
            cur.execute("DELETE FROM book_catalog")
            cur.execute("DELETE FROM branches")
        conn.commit()
    finally:
        conn.close()
    time.sleep(1.0)


def seed_data(force_reset: bool = False):
    if force_reset:
        reset_all_data()

    # Check if already seeded
    hq_conn = get_raw_conn("hq_db", autocommit=True)
    try:
        with hq_conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM book_catalog")
            existing_books = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM member_private")
            existing_members = cur.fetchone()[0]
    finally:
        hq_conn.close()

    if existing_books >= len(BOOKS_SEED) and existing_members >= 60 and not force_reset:
        print("[SEED] Database already seeded (30+ books, 60+ members). Skipping seed (use --reset to re-seed).")
        return

    print("[SEED] Inserting master data on HQ (branches & 30 books)...")
    hq_conn = get_raw_conn("hq_db", autocommit=False)
    try:
        with hq_conn.cursor() as cur:
            for b in BRANCHES_SEED:
                cur.execute(
                    """
                    INSERT INTO branches (branch_id, branch_name, city, address, phone)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (branch_id) DO UPDATE SET
                        branch_name = EXCLUDED.branch_name,
                        city = EXCLUDED.city,
                        address = EXCLUDED.address,
                        phone = EXCLUDED.phone
                    """,
                    b,
                )
            for book in BOOKS_SEED:
                cur.execute(
                    """
                    INSERT INTO book_catalog (isbn, title, author, category, publisher, publish_year)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (isbn) DO UPDATE SET
                        title = EXCLUDED.title,
                        author = EXCLUDED.author,
                        category = EXCLUDED.category,
                        publisher = EXCLUDED.publisher,
                        publish_year = EXCLUDED.publish_year
                    """,
                    book,
                )
            cur.execute(
                "INSERT INTO audit_log (node, action, details) VALUES ('hq_db', 'SEED_MASTER', %s)",
                (f"Seeded {len(BRANCHES_SEED)} branches and {len(BOOKS_SEED)} books on HQ.",),
            )
        hq_conn.commit()
    finally:
        hq_conn.close()

    print("[SEED] Waiting for logical replication to sync branches & book_catalog to all 3 branches...")
    if not wait_for_replication_sync(len(BRANCHES_SEED), len(BOOKS_SEED), timeout=30):
        raise RuntimeError("Logical replication did not sync master tables within timeout!")
    print("  [OK] All 3 branches received 3 branches and 30 books via logical replication!")

    # Seed copies across all 3 branches (3-6 copies per book distributed across branches, ~90 copies total)
    print("[SEED] Inserting physical book copies across khi_db, lhr_db, and isb_db...")
    copy_ids_by_branch = {1: [], 2: [], 3: []}
    branch_shelf_prefix = {1: "KHI", 2: "LHR", 3: "ISB"}

    for bnode in BRANCH_NODES:
        bid = NODES[bnode]["branch_id"]
        conn = get_raw_conn(bnode, autocommit=False)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM book_copies")
                if cur.fetchone()[0] > 0:
                    cur.execute("SELECT copy_id, isbn FROM book_copies ORDER BY copy_id")
                    copy_ids_by_branch[bid] = cur.fetchall()
                    conn.commit()
                    continue

                for idx, book in enumerate(BOOKS_SEED):
                    isbn = book[0]
                    # Vary distribution so some books are on all 3 branches, some on 2, some on 1
                    # giving realistic cross-branch search scenarios!
                    pattern = (idx + bid) % 5
                    if pattern == 0:
                        num_copies = 2
                    elif pattern in (1, 2, 3):
                        num_copies = 1
                    else:
                        num_copies = 0  # Not at this branch -> great for cross-branch search demo!

                    for c in range(num_copies):
                        shelf = f"{branch_shelf_prefix[bid]}-{chr(65 + (idx % 6))}{(idx % 9) + 1}-{c + 1}"
                        status = "lost" if (idx == 28 and bid == 2 and c == 0) else "available"
                        cur.execute(
                            """
                            INSERT INTO book_copies (isbn, branch_id, status, shelf_location)
                            VALUES (%s, %s, %s, %s)
                            RETURNING copy_id, isbn
                            """,
                            (isbn, bid, status, shelf),
                        )
                        copy_ids_by_branch[bid].append(cur.fetchone())

                cur.execute(
                    "INSERT INTO audit_log (node, action, details) VALUES (%s, 'SEED_COPIES', %s)",
                    (bnode, f"Seeded {len(copy_ids_by_branch[bid])} book copies on {bnode}."),
                )
            conn.commit()
            print(f"  [OK] {bnode}: {len(copy_ids_by_branch[bid])} copies inserted.")
        finally:
            conn.close()

    # Seed 20 members per branch (member_core on branch + member_private on HQ)
    print("[SEED] Inserting 60 members (20 per branch) across vertical & horizontal fragments...")
    member_ids_by_branch = {1: [], 2: [], 3: []}
    today = date.today()

    hq_conn = get_raw_conn("hq_db", autocommit=False)
    try:
        hq_cur = hq_conn.cursor()
        for bnode in BRANCH_NODES:
            bid = NODES[bnode]["branch_id"]
            b_conn = get_raw_conn(bnode, autocommit=False)
            try:
                with b_conn.cursor() as b_cur:
                    b_cur.execute("SELECT COUNT(*) FROM member_core")
                    if b_cur.fetchone()[0] > 0:
                        b_cur.execute("SELECT member_id FROM member_core ORDER BY member_id")
                        member_ids_by_branch[bid] = [r[0] for r in b_cur.fetchall()]
                        b_conn.commit()
                        continue

                    for idx, name in enumerate(MEMBER_NAMES[bid], start=1):
                        joined = today - timedelta(days=30 + idx * 14 + bid * 7)
                        m_status = "suspended" if idx == 20 else "active"
                        b_cur.execute(
                            """
                            INSERT INTO member_core (full_name, home_branch_id, membership_status, joined_date)
                            VALUES (%s, %s, %s, %s)
                            RETURNING member_id
                            """,
                            (name, bid, m_status, joined),
                        )
                        mid = b_cur.fetchone()[0]
                        member_ids_by_branch[bid].append(mid)

                        slug = name.lower().replace(" ", ".")
                        email = f"{slug}.{mid}@dlms.edu.pk"
                        phone = f"{PHONE_PREFIX[bid]}-{1000000 + bid * 100000 + idx * 137}"
                        address = f"House {10 + idx}, {CITY_STREETS[bid][idx % len(CITY_STREETS[bid])]}"
                        cnic = f"{CITY_CODES[bid]}-{1000000 + bid * 50000 + idx * 913}-{(idx % 9) + 1}"

                        hq_cur.execute(
                            """
                            INSERT INTO member_private (member_id, email, phone, address, cnic)
                            VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (member_id) DO NOTHING
                            """,
                            (mid, email, phone, address, cnic),
                        )

                    b_cur.execute(
                        "INSERT INTO audit_log (node, action, details) VALUES (%s, 'SEED_MEMBERS', %s)",
                        (bnode, f"Seeded {len(member_ids_by_branch[bid])} members on {bnode} (core) + hq_db (private)."),
                    )
                b_conn.commit()
                print(f"  [OK] {bnode}: {len(member_ids_by_branch[bid])} members inserted (core + HQ private).")
            finally:
                b_conn.close()

        hq_cur.execute(
            "INSERT INTO audit_log (node, action, details) VALUES ('hq_db', 'SEED_MEMBER_PRIVATE', 'Seeded 60 member_private vertical fragment records on HQ.')"
        )
        hq_conn.commit()
    finally:
        hq_conn.close()

    # Seed 18 sample borrowings: mix of local active, cross-branch active, overdue (local & cross), and returned
    print("[SEED] Inserting 18 sample borrowings (local, cross-branch, overdue, and returned)...")
    # Tuple format: (copy_branch, copy_idx, member_branch, member_idx, borrow_days_ago, due_offset_from_borrow, return_offset_from_borrow_or_None)
    borrowing_plan = [
        # Active Local (not overdue)
        (1, 0, 1, 0, 4, 14, None),
        (1, 1, 1, 1, 3, 14, None),
        (2, 0, 2, 0, 5, 14, None),
        (2, 1, 2, 1, 2, 14, None),
        (3, 0, 3, 0, 6, 14, None),
        # Active Cross-Branch (not overdue)
        (2, 2, 1, 2, 4, 14, None),   # Karachi member borrows Lahore copy
        (3, 1, 1, 3, 3, 14, None),   # Karachi member borrows Islamabad copy
        (1, 2, 2, 2, 5, 14, None),   # Lahore member borrows Karachi copy
        (1, 3, 3, 1, 2, 14, None),   # Islamabad member borrows Karachi copy
        # Overdue Active (Local + Cross-branch -> shows live Rs 10/day fines!)
        (1, 4, 1, 4, 24, 14, None),  # 10 days overdue -> Rs 100
        (2, 3, 2, 3, 21, 14, None),  # 7 days overdue -> Rs 70
        (3, 2, 2, 4, 26, 14, None),  # Cross-branch (Lahore member, Islamabad copy), 12 days overdue -> Rs 120
        (1, 5, 3, 2, 19, 14, None),  # Cross-branch (Islamabad member, Karachi copy), 5 days overdue -> Rs 50
        # Returned (some on time, some late with recorded fine)
        (1, 6, 1, 0, 40, 14, 10),    # On time
        (2, 4, 2, 0, 35, 14, 18),    # 4 days late -> Rs 40 fine
        (3, 3, 1, 0, 32, 14, 12),    # Cross-branch returned on time
        (2, 5, 3, 0, 28, 14, 20),    # Cross-branch returned 6 days late -> Rs 60 fine
        (1, 0, 2, 1, 50, 14, 11),    # Earlier completed cross-branch loan on same popular book
    ]

    # Check if already seeded
    existing_borrows = 0
    for bnode in BRANCH_NODES:
        conn = get_raw_conn(bnode, autocommit=True)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM borrowings")
                existing_borrows += cur.fetchone()[0]
        finally:
            conn.close()

    if existing_borrows > 0:
        print(f"  [OK] Borrowings already present ({existing_borrows} rows). Skipping borrowing seed.")
        return

    for copy_bid, copy_idx, mem_bid, mem_idx, borrow_ago, loan_days, ret_after in borrowing_plan:
        copy_node = [n for n in BRANCH_NODES if NODES[n]["branch_id"] == copy_bid][0]
        copy_id = copy_ids_by_branch[copy_bid][copy_idx][0]
        member_id = member_ids_by_branch[mem_bid][mem_idx]

        b_date = today - timedelta(days=borrow_ago)
        d_date = b_date + timedelta(days=loan_days)
        if ret_after is not None:
            r_date = b_date + timedelta(days=ret_after)
            late_days = max(0, (r_date - d_date).days)
            fine = late_days * 10
            status = "returned"
        else:
            r_date = None
            late_days = max(0, (today - d_date).days)
            fine = 0
            status = "overdue" if late_days > 0 else "active"

        conn = get_raw_conn(copy_node, autocommit=False)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO borrowings (
                        copy_id, member_id, member_branch_id, copy_branch_id,
                        borrow_date, due_date, return_date, fine_amount, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (copy_id, member_id, mem_bid, copy_bid, b_date, d_date, r_date, fine, status),
                )
                if r_date is None:
                    cur.execute("UPDATE book_copies SET status = 'borrowed' WHERE copy_id = %s", (copy_id,))
            conn.commit()
        finally:
            conn.close()

        # If cross-branch, also record audit entry on member's home branch
        if mem_bid != copy_bid:
            mem_node = [n for n in BRANCH_NODES if NODES[n]["branch_id"] == mem_bid][0]
            m_conn = get_raw_conn(mem_node, autocommit=True)
            try:
                with m_conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO audit_log (node, action, details) VALUES (%s, 'SEED_CROSS_BORROW', %s)",
                        (mem_node, f"Member {member_id} borrowed copy {copy_id} from {copy_node}."),
                    )
            finally:
                m_conn.close()

    print("  [OK] 18 sample borrowings inserted across branches.")


def print_summary():
    print("\n" + "=" * 72)
    print("DISTRIBUTED LIBRARY MANAGEMENT SYSTEM — SETUP SUMMARY")
    print("=" * 72)
    for node in ALL_NODES:
        conn = get_raw_conn(node, autocommit=True)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM branches")
                b_cnt = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM book_catalog")
                k_cnt = cur.fetchone()[0]
                if node == "hq_db":
                    cur.execute("SELECT COUNT(*) FROM member_private")
                    mp_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM all_book_copies")
                    ac_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM all_members")
                    am_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM all_borrowings")
                    ab_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM pg_stat_replication")
                    rep_cnt = cur.fetchone()[0]
                    print(
                        f"  {node:7s} (port {NODES[node]['port']}): "
                        f"branches={b_cnt}, catalog={k_cnt}, member_private={mp_cnt}, "
                        f"FDW totals=[copies={ac_cnt}, members={am_cnt}, loans={ab_cnt}], "
                        f"active_replicas={rep_cnt}"
                    )
                else:
                    cur.execute("SELECT COUNT(*) FROM book_copies")
                    c_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM member_core")
                    m_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM borrowings")
                    l_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM pg_stat_subscription WHERE pid IS NOT NULL")
                    sub_cnt = cur.fetchone()[0]
                    print(
                        f"  {node:7s} (port {NODES[node]['port']}): "
                        f"branches={b_cnt}, catalog={k_cnt}, copies={c_cnt}, "
                        f"members={m_cnt}, borrowings={l_cnt}, sub_active={sub_cnt}"
                    )
        finally:
            conn.close()
    print("=" * 72)
    print("Ready! Start the web application with:  python app.py")
    print("=" * 72)


def main():
    parser = argparse.ArgumentParser(description="Initialize Distributed Library Management System databases.")
    parser.add_argument("--reset", action="store_true", help="Clear existing operational data and re-seed.")
    parser.add_argument(
        "--local-pg",
        action="store_true",
        default=os.environ.get("DLMS_LOCAL_PG", "").lower() in ("1", "true", "yes"),
        help="Use local host/port endpoints (127.0.0.1:5430-5433) for FDW & replication instead of Docker hostnames.",
    )
    args = parser.parse_args()
    local_pg = args.local_pg

    print("[1/6] Waiting for all 4 PostgreSQL 16 nodes to accept connections...")
    for node in ALL_NODES:
        wait_for_node(node)
        print(f"  [OK] {node} (port {NODES[node]['port']}) is ready.")

    print("[2/6] Initializing HQ schema, publication, and fragment catalog...")
    run_sql_file("hq_db", SQL_HQ_DIR / "01_schema.sql")
    run_sql_file("hq_db", SQL_HQ_DIR / "02_publication.sql")
    run_sql_file("hq_db", SQL_HQ_DIR / "05_seed_fragment_map.sql")
    print("  [OK] HQ schema and publication hq_catalog_pub initialized.")

    print("[3/6] Initializing branch schemas (khi_db, lhr_db, isb_db) and logical subscriptions...")
    for bnode in BRANCH_NODES:
        cfg = NODES[bnode]
        run_sql_file(
            bnode,
            SQL_BRANCH_DIR / "01_schema.sql",
            replacements={
                "{BRANCH_ID}": cfg["branch_id"],
                "{NODE_NAME}": bnode,
            },
        )
        ok = setup_branch_subscription(bnode, cfg["sub_name"], local_pg=local_pg)
        if not ok:
            print(f"  [WARN] Could not configure logical subscription on {bnode}; fallback sync queue will be used.")

    print("[4/6] Configuring Foreign Data Wrappers (postgres_fdw) across all 4 nodes...")
    hq_host, hq_port = get_peer_endpoint("hq_db", local_pg=local_pg)
    khi_host, khi_port = get_peer_endpoint("khi_db", local_pg=local_pg)
    lhr_host, lhr_port = get_peer_endpoint("lhr_db", local_pg=local_pg)
    isb_host, isb_port = get_peer_endpoint("isb_db", local_pg=local_pg)
    run_sql_file(
        "hq_db",
        SQL_HQ_DIR / "03_fdw.sql",
        replacements={
            "{KHI_HOST}": khi_host,
            "{KHI_PORT}": khi_port,
            "{LHR_HOST}": lhr_host,
            "{LHR_PORT}": lhr_port,
            "{ISB_HOST}": isb_host,
            "{ISB_PORT}": isb_port,
        },
    )
    run_sql_file("hq_db", SQL_HQ_DIR / "04_views.sql")
    print("  [OK] HQ FDW servers, foreign tables, global views, and 6 report views created.")

    for bnode in BRANCH_NODES:
        peers = [n for n in BRANCH_NODES if n != bnode]
        p1, p2 = NODES[peers[0]], NODES[peers[1]]
        p1_host, p1_port = get_peer_endpoint(peers[0], local_pg=local_pg)
        p2_host, p2_port = get_peer_endpoint(peers[1], local_pg=local_pg)
        run_sql_file(
            bnode,
            SQL_BRANCH_DIR / "03_fdw.sql",
            replacements={
                "{NODE_NAME}": bnode,
                "{HQ_HOST}": hq_host,
                "{HQ_PORT}": hq_port,
                "{PEER1_NODE}": p1["docker_host"],
                "{PEER1_HOST}": p1_host,
                "{PEER1_PORT}": p1_port,
                "{PEER1_PREFIX}": p1["prefix"],
                "{PEER2_NODE}": p2["docker_host"],
                "{PEER2_HOST}": p2_host,
                "{PEER2_PORT}": p2_port,
                "{PEER2_PREFIX}": p2["prefix"],
            },
        )
        print(f"  [OK] {bnode} FDW configured (hq_srv, {p1['prefix']}_srv, {p2['prefix']}_srv).")

    print("[5/6] Seeding distributed dataset...")
    seed_data(force_reset=args.reset)

    print("[6/6] Verifying distributed setup...")
    print_summary()


if __name__ == "__main__":
    main()
