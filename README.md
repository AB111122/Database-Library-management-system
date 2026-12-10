# Distributed Library Management System (DLMS)

A complete, runnable **4-node Distributed Database Management System** built for a *Database Administration and Management* course using **PostgreSQL 16**, **Docker Compose**, **Python + Flask + raw `psycopg2` SQL** (no ORM), and **Tailwind CSS + Chart.js + Vanilla JS**.

Every core distributed DBA concept is implemented natively inside PostgreSQL 16 and inspectable live through a dedicated **DBA Console**:

- **4 Independent PostgreSQL 16 Nodes** (`hq_db:5430`, `khi_db:5431`, `lhr_db:5432`, `isb_db:5433`)
- **Native Logical Replication** (`CREATE PUBLICATION` on HQ -> `CREATE SUBSCRIPTION` on all 3 branches) with read-only trigger protection on branch replicas
- **Horizontal Fragmentation** (`book_copies`, `member_core`, `borrowings`) enforced with per-node `CHECK` constraints and collision-free `BIGINT` IDs (`branch_id * 1,000,000 + seq`)
- **Vertical Fragmentation** (`member_core` on branch nodes + `member_private` PII isolated on HQ), reconstructed via `postgres_fdw`
- **Distributed Query Processing (`postgres_fdw`)** across both HQ global views (6 centralized reports + `EXPLAIN (VERBOSE)` Foreign Scan viewer) and branch-to-branch availability search
- **Two-Phase Commit (2PC)** (`PREPARE TRANSACTION` / `COMMIT PREPARED` / `ROLLBACK PREPARED`) with `SELECT ... FOR UPDATE` double-borrow concurrency control, a **Simulate Failure** toggle, and a `pg_prepared_xacts` inspector/resolver
- **10-Point Distributed Consistency Checker** verifying MD5 checksums of replicated tables, horizontal placement, FDW union completeness, vertical 1:1 bijection, and 2PC cleanliness

---

## Prerequisites

- **Docker** & **Docker Compose** (v2+)
- **Python 3.11+** (tested on Python 3.12) & `pip`

---

## Quick Start

1. **Clone the repository and install Python dependencies**:
   ```bash
   git clone https://github.com/AB111122/Database-Library-management-system.git
   cd Database-Library-management-system
   pip install -r requirements.txt
   ```

2. **Start all 4 PostgreSQL 16 nodes**:
   ```bash
   docker compose up -d
   ```

3. **Initialize schemas, logical replication, FDW servers, views, and seed data**:
   ```bash
   python setup.py
   ```
   *(Re-running `python setup.py` is safe and idempotent. Use `python setup.py --reset` to wipe operational tables and re-seed cleanly.)*

4. **Launch the Flask web application**:
   ```bash
   python app.py
   ```

5. **Open the application in your browser**:
   - Web GUI: **http://localhost:5000**
   - DBA Console: **http://localhost:5000/dba**

---

## Running the Automated Test Suite

Run the full distributed `pytest` suite (verifies fragmentation `CHECK` constraints, read-only branch triggers, live logical replication, vertical+horizontal member isolation, 2PC commit & rollback, concurrent double-borrow prevention, centralized reports, `EXPLAIN` Foreign Scans, prepared transaction resolution, and the 10-point consistency checker):

```bash
pytest -v
```

---

## Cluster Node Summary

| Node Container | Host Port | Role | Stored Data |
| :--- | :---: | :--- | :--- |
| `hq_db` (`dlms_hq_db`) | `5430` | Headquarters (Central) | Master `branches`, `book_catalog` (Publisher); vertical fragment `member_private`; `fragment_map`; `audit_log`; FDW views & 6 reports |
| `khi_db` (`dlms_khi_db`) | `5431` | Karachi Branch (`branch_id = 1`) | RO replicas of `branches` & `book_catalog`; horizontal fragments (`branch_id = 1`) of `book_copies`, `member_core`, `borrowings`; branch FDWs |
| `lhr_db` (`dlms_lhr_db`) | `5432` | Lahore Branch (`branch_id = 2`) | RO replicas of `branches` & `book_catalog`; horizontal fragments (`branch_id = 2`) of `book_copies`, `member_core`, `borrowings`; branch FDWs |
| `isb_db` (`dlms_isb_db`) | `5433` | Islamabad Branch (`branch_id = 3`) | RO replicas of `branches` & `book_catalog`; horizontal fragments (`branch_id = 3`) of `book_copies`, `member_core`, `borrowings`; branch FDWs |

All containers run with `postgres / postgres` (database `dlms`) and PostgreSQL flags:
`-c wal_level=logical -c max_prepared_transactions=20 -c max_connections=100`.

---

## Project Structure

```text
├── docker-compose.yml          # 4 PostgreSQL 16 containers on shared dlms_net
├── requirements.txt            # Flask, psycopg2-binary, pytest, requests
├── setup.py                    # Waits for nodes, runs SQL scripts, wires replication & FDW, seeds data
├── db.py                       # Per-node ThreadedConnectionPool, raw 2PC connections, health checks
├── app.py                      # Flask routes & REST JSON API
├── services/
│   ├── books.py                # HQ catalog CRUD, branch-routed copies, branch FDW availability search
│   ├── members.py              # Vertical + horizontal member reconstruction & 2PC registration/update
│   ├── borrow.py               # Local ACID & Cross-Branch 2PC borrow/return, FOR UPDATE locking, renew
│   ├── reports.py              # 6 centralized HQ report views, EXPLAIN (VERBOSE), dashboard summary
│   └── dba.py                  # Fragmentation map, replication monitor, consistency checker, prepared xacts
├── sql/
│   ├── hq/                     # 01_schema, 02_publication, 03_fdw, 04_views, 05_seed_fragment_map
│   └── branch/                 # 01_schema (with CHECK & RO triggers), 02_subscription, 03_fdw
├── templates/                  # Jinja + Tailwind CSS CDN UI (base, dashboard, books, members, borrow, reports, dba)
├── static/                     # Custom CSS & vanilla JS Fetch API controllers
├── tests/test_distributed.py   # 12 end-to-end distributed database tests
├── docs/
│   ├── ERD.md                  # Mermaid Entity-Relationship Diagram
│   └── architecture.md         # Mermaid topology, allocation matrix, 2PC sequence diagram
└── DEMO.md                     # Exact click-by-click classroom presentation guide
```

---

## Key REST API Endpoints

- `GET /api/nodes/health` — Live connectivity, latency, WAL & 2PC config of all 4 nodes
- `GET/POST /api/books`, `PUT/DELETE /api/books/<isbn>` — Catalog CRUD on HQ (replicates to branches)
- `GET/POST /api/copies` — List or insert physical copies on specific branch fragments
- `GET /api/books/search-across-branches?q=...&from_branch_id=1` — Distributed branch FDW availability search
- `GET/POST /api/members`, `GET/PUT /api/members/<id>` — Vertical + horizontal member reconstruction & 2PC writes
- `GET /api/borrowings`, `POST /api/borrow`, `POST /api/return`, `POST /api/renew` — Local & 2PC lending flows
- `GET /api/reports/<report_key>` — Run any of the 6 centralized HQ views
- `GET /api/dba/fragments`, `/api/dba/replication`, `/api/dba/consistency`, `/api/dba/explain?report=...`
- `GET /api/dba/prepared-xacts`, `POST /api/dba/prepared-xacts/resolve`, `POST /api/dba/simulate-failure`

---

## Documentation & Presentation

- **Entity-Relationship Diagram**: [docs/ERD.md](docs/ERD.md)
- **System Architecture & Allocation Tables**: [docs/architecture.md](docs/architecture.md)
- **Click-by-Click Classroom Demo Flow**: [DEMO.md](DEMO.md)

---

## Stopping & Cleaning Up

```bash
# Stop containers (keeps data volumes)
docker compose down

# Stop containers and wipe all PostgreSQL volumes for a completely clean restart
docker compose down -v
```