"""Database connection manager and per-node connection pools for the Distributed Library Management System."""

import os
import threading
import time
from contextlib import contextmanager
from decimal import Decimal
from datetime import date, datetime

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

DB_HOST = os.environ.get("DLMS_DB_HOST", "127.0.0.1")
DB_NAME = os.environ.get("DLMS_DB_NAME", "dlms")
DB_USER = os.environ.get("DLMS_DB_USER", "postgres")
DB_PASSWORD = os.environ.get("DLMS_DB_PASSWORD", "postgres")

NODES = {
    "hq_db": {
        "name": "hq_db",
        "label": "Headquarters (HQ)",
        "city": "Central",
        "role": "hq",
        "branch_id": None,
        "prefix": "hq",
        "host": os.environ.get("HQ_DB_HOST", DB_HOST),
        "port": int(os.environ.get("HQ_DB_PORT", 5430)),
        "docker_host": "hq_db",
    },
    "khi_db": {
        "name": "khi_db",
        "label": "Karachi Branch",
        "city": "Karachi",
        "role": "branch",
        "branch_id": 1,
        "prefix": "khi",
        "host": os.environ.get("KHI_DB_HOST", DB_HOST),
        "port": int(os.environ.get("KHI_DB_PORT", 5431)),
        "docker_host": "khi_db",
        "sub_name": "khi_catalog_sub",
    },
    "lhr_db": {
        "name": "lhr_db",
        "label": "Lahore Branch",
        "city": "Lahore",
        "role": "branch",
        "branch_id": 2,
        "prefix": "lhr",
        "host": os.environ.get("LHR_DB_HOST", DB_HOST),
        "port": int(os.environ.get("LHR_DB_PORT", 5432)),
        "docker_host": "lhr_db",
        "sub_name": "lhr_catalog_sub",
    },
    "isb_db": {
        "name": "isb_db",
        "label": "Islamabad Branch",
        "city": "Islamabad",
        "role": "branch",
        "branch_id": 3,
        "prefix": "isb",
        "host": os.environ.get("ISB_DB_HOST", DB_HOST),
        "port": int(os.environ.get("ISB_DB_PORT", 5433)),
        "docker_host": "isb_db",
        "sub_name": "isb_catalog_sub",
    },
}

BRANCH_NODES = ["khi_db", "lhr_db", "isb_db"]
ALL_NODES = ["hq_db", "khi_db", "lhr_db", "isb_db"]

BRANCH_ID_TO_NODE = {
    1: "khi_db",
    2: "lhr_db",
    3: "isb_db",
}

NODE_TO_BRANCH_ID = {
    "khi_db": 1,
    "lhr_db": 2,
    "isb_db": 3,
}

_pools = {}
_pool_lock = threading.Lock()


def branch_id_to_node(branch_id: int) -> str:
    try:
        bid = int(branch_id)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid branch_id: {branch_id}")
    if bid not in BRANCH_ID_TO_NODE:
        raise ValueError(f"Unknown branch_id: {bid}. Valid values: 1 (Karachi), 2 (Lahore), 3 (Islamabad).")
    return BRANCH_ID_TO_NODE[bid]


def get_dsn(node_name: str) -> dict:
    if node_name not in NODES:
        raise ValueError(f"Unknown database node: {node_name}")
    cfg = NODES[node_name]
    return {
        "host": cfg["host"],
        "port": cfg["port"],
        "dbname": DB_NAME,
        "user": DB_USER,
        "password": DB_PASSWORD,
        "connect_timeout": 5,
    }


def get_pool(node_name: str) -> ThreadedConnectionPool:
    with _pool_lock:
        pool = _pools.get(node_name)
        if pool is None or pool.closed:
            dsn = get_dsn(node_name)
            pool = ThreadedConnectionPool(minconn=1, maxconn=15, **dsn)
            _pools[node_name] = pool
        return pool


def get_raw_conn(node_name: str, autocommit: bool = True):
    """Open a dedicated non-pooled connection (used for 2PC PREPARE/COMMIT/ROLLBACK and setup)."""
    conn = psycopg2.connect(**get_dsn(node_name))
    conn.autocommit = autocommit
    return conn


@contextmanager
def get_conn(node_name: str):
    """Borrow a connection from the node's pool, committing on success or rolling back on error."""
    pool = get_pool(node_name)
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            pool.putconn(conn)
        except Exception:
            pass


def serialize_value(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def serialize_row(row):
    if row is None:
        return None
    return {k: serialize_value(v) for k, v in dict(row).items()}


def serialize_rows(rows):
    return [serialize_row(r) for r in rows]


def query_all(node_name: str, sql: str, params=None) -> list[dict]:
    with get_conn(node_name) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return serialize_rows(cur.fetchall())


def query_one(node_name: str, sql: str, params=None) -> dict | None:
    with get_conn(node_name) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return serialize_row(cur.fetchone())


def execute_sql(node_name: str, sql: str, params=None, returning: bool = False):
    with get_conn(node_name) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            if returning:
                return serialize_row(cur.fetchone())
            return cur.rowcount


def log_audit(node_name: str, action: str, details: str, cur=None):
    """Insert an audit_log record on the specified node (reusing an active cursor if provided)."""
    sql = "INSERT INTO audit_log (node, action, details) VALUES (%s, %s, %s)"
    if cur is not None:
        cur.execute(sql, (node_name, action, details))
    else:
        execute_sql(node_name, sql, (node_name, action, details))


def check_node_health(node_name: str) -> dict:
    cfg = NODES[node_name]
    t0 = time.perf_counter()
    try:
        conn = psycopg2.connect(**get_dsn(node_name))
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), pg_is_in_recovery(), current_setting('wal_level'), current_setting('max_prepared_transactions')")
            row = cur.fetchone()
        conn.close()
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "node": node_name,
            "label": cfg["label"],
            "city": cfg["city"],
            "role": cfg["role"],
            "branch_id": cfg["branch_id"],
            "port": cfg["port"],
            "status": "online",
            "latency_ms": latency_ms,
            "database": row[0],
            "wal_level": row[2],
            "max_prepared_transactions": int(row[3]),
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "node": node_name,
            "label": cfg["label"],
            "city": cfg["city"],
            "role": cfg["role"],
            "branch_id": cfg["branch_id"],
            "port": cfg["port"],
            "status": "offline",
            "latency_ms": latency_ms,
            "error": str(exc),
        }


def close_all_pools():
    with _pool_lock:
        for pool in _pools.values():
            try:
                pool.closeall()
            except Exception:
                pass
        _pools.clear()
