# Distributed System Architecture — DLMS

## 1. Cluster Topology Diagram

```mermaid
flowchart TD
    UI["Web GUI (Tailwind CSS + Chart.js + Fetch API)"]
    APP["Flask Backend & 2PC Transaction Coordinator (Python + psycopg2 raw SQL)"]

    HQ["hq_db :5430\nHeadquarters (Central Node)\n- branches & book_catalog (Master/Publisher)\n- member_private (Vertical #2 PII)\n- fragment_map & audit_log\n- FDW Views & 6 Central Reports"]

    KHI["khi_db :5431\nKarachi Branch (branch_id = 1)\n- branches & book_catalog (RO Replica)\n- book_copies (branch_id = 1)\n- member_core (home_branch_id = 1)\n- borrowings (copy_branch_id = 1)"]

    LHR["lhr_db :5432\nLahore Branch (branch_id = 2)\n- branches & book_catalog (RO Replica)\n- book_copies (branch_id = 2)\n- member_core (home_branch_id = 2)\n- borrowings (copy_branch_id = 2)"]

    ISB["isb_db :5433\nIslamabad Branch (branch_id = 3)\n- branches & book_catalog (RO Replica)\n- book_copies (branch_id = 3)\n- member_core (home_branch_id = 3)\n- borrowings (copy_branch_id = 3)"]

    UI <--> APP
    APP <-->|"Catalog writes, Reports, 2PC (Member Reg)"| HQ
    APP <-->|"Local & 2PC Borrow/Return, Branch Reads"| KHI
    APP <-->|"Local & 2PC Borrow/Return, Branch Reads"| LHR
    APP <-->|"Local & 2PC Borrow/Return, Branch Reads"| ISB

    HQ -.->|"Logical Replication (hq_catalog_pub)"| KHI
    HQ -.->|"Logical Replication (hq_catalog_pub)"| LHR
    HQ -.->|"Logical Replication (hq_catalog_pub)"| ISB

    HQ <==>|"postgres_fdw"| KHI
    HQ <==>|"postgres_fdw"| LHR
    HQ <==>|"postgres_fdw"| ISB
    KHI <==>|"Branch FDW"| LHR
    LHR <==>|"Branch FDW"| ISB
    KHI <==>|"Branch FDW"| ISB
```

---

## 2. Fragmentation & Allocation Matrix

| Table | Strategy | Fragment Name(s) | Predicate / Columns | Allocated Node(s) | Integrity Enforcement |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `branches` | **Replicated** | `branches_hq`, `branches_khi`, `branches_lhr`, `branches_isb` | All rows | Master: `hq_db`<br>RO Replicas: `khi_db`, `lhr_db`, `isb_db` | Logical publication `hq_catalog_pub` + read-only branch triggers |
| `book_catalog` | **Replicated** | `book_catalog_hq`, `book_catalog_khi`, `book_catalog_lhr`, `book_catalog_isb` | All rows | Master: `hq_db`<br>RO Replicas: `khi_db`, `lhr_db`, `isb_db` | Logical publication `hq_catalog_pub` + read-only branch triggers |
| `member_private` | **Vertical (#2)** | `member_private_hq` | `(member_id, email, phone, address, cnic)` | `hq_db` only | `PRIMARY KEY (member_id)`, `UNIQUE (email)`, `UNIQUE (cnic)` |
| `member_core` | **Vertical (#1) + Horizontal** | `member_core_khi`<br>`member_core_lhr`<br>`member_core_isb` | `home_branch_id = 1`<br>`home_branch_id = 2`<br>`home_branch_id = 3` | `khi_db`<br>`lhr_db`<br>`isb_db` | `CHECK (home_branch_id = <B>)` per branch + 2PC registration with HQ |
| `book_copies` | **Horizontal** | `book_copies_khi`<br>`book_copies_lhr`<br>`book_copies_isb` | `branch_id = 1`<br>`branch_id = 2`<br>`branch_id = 3` | `khi_db`<br>`lhr_db`<br>`isb_db` | `CHECK (branch_id = <B>)`, `CHECK (status IN ('available','borrowed','lost'))` |
| `borrowings` | **Horizontal** | `borrowings_khi`<br>`borrowings_lhr`<br>`borrowings_isb` | `copy_branch_id = 1`<br>`copy_branch_id = 2`<br>`copy_branch_id = 3` | `khi_db`<br>`lhr_db`<br>`isb_db` | `CHECK (copy_branch_id = <B>)`, `FK (copy_id)` to local copy |
| `fragment_map` | **Central Metadata** | — | Catalog of all fragments | `hq_db` | Read by DBA Console Allocation tab |
| `audit_log` | **Local per Node** | — | Node-local event log | All 4 nodes | Federated via `hq_db.all_audit_log` |

---

## 3. Logical Replication & Read-Only Branch Protection

- Every PostgreSQL 16 container starts with:
  ```text
  -c wal_level=logical -c max_prepared_transactions=20 -c max_connections=100
  ```
- `hq_db` defines `CREATE PUBLICATION hq_catalog_pub FOR TABLE branches, book_catalog;`.
- Each branch subscribes via `CREATE SUBSCRIPTION <node>_catalog_sub ... PUBLICATION hq_catalog_pub`.
- Each branch attaches a `BEFORE INSERT OR UPDATE OR DELETE` trigger (`enforce_readonly_replicated()`) to `branches` and `book_catalog`. Because PostgreSQL logical replication apply workers run with `session_replication_role = 'replica'`, regular triggers are skipped by replication while **blocking all direct client writes** on branch replicas (`SQLSTATE 42501`).

---

## 4. Two-Phase Commit (2PC) Protocol Flow

Cross-branch borrows, cross-branch returns, and member registrations coordinate atomically across two PostgreSQL nodes using native `PREPARE TRANSACTION`, `COMMIT PREPARED`, and `ROLLBACK PREPARED`.

```mermaid
sequenceDiagram
    participant Coord as Flask 2PC Coordinator
    participant CopyNode as Copy Branch (e.g. lhr_db)
    participant MemberNode as Member Branch (e.g. khi_db)

    Note over Coord,MemberNode: Phase 1 — Prepare (Voting)
    Coord->>CopyNode: BEGIN; SELECT ... FOR UPDATE (book_copies)
    Coord->>CopyNode: INSERT INTO borrowings; UPDATE book_copies SET status='borrowed'
    Coord->>CopyNode: INSERT INTO audit_log; PREPARE TRANSACTION 'gid_lhr'
    CopyNode-->>Coord: VOTE YES (Prepared durably in WAL)

    Coord->>MemberNode: BEGIN; SELECT member_core FOR SHARE; INSERT audit_log
    alt Normal Execution
        Coord->>MemberNode: PREPARE TRANSACTION 'gid_khi'
        MemberNode-->>Coord: VOTE YES (Prepared durably in WAL)
        Note over Coord,MemberNode: Phase 2 — Commit
        Coord->>CopyNode: COMMIT PREPARED 'gid_lhr'
        Coord->>MemberNode: COMMIT PREPARED 'gid_khi'
        CopyNode-->>Coord: COMMITTED
        MemberNode-->>Coord: COMMITTED
    else Simulate-Failure Enabled (or Participant 2 Error)
        MemberNode-->>Coord: VOTE NO / ERROR at PREPARE
        Note over Coord,MemberNode: Phase 2 — Abort & Cleanup
        Coord->>MemberNode: ROLLBACK
        Coord->>CopyNode: ROLLBACK PREPARED 'gid_lhr'
        CopyNode-->>Coord: ROLLED BACK (Copy remains 'available')
    end
```

---

## 5. Distributed Query Processing (`postgres_fdw`)

- **Centralized HQ Views**: `all_book_copies`, `all_member_core`, `all_members` (joins unioned branch fragments with `hq_db.member_private`), `all_borrowings`, and `all_audit_log`.
- **Six Report Views on HQ**: `rpt_branch_inventory`, `rpt_active_borrowings`, `rpt_overdue_fines`, `rpt_most_borrowed_books`, `rpt_members_top_borrowers`, and `rpt_cross_branch_activity`.
- **Branch-to-Branch FDW**: Every branch creates foreign servers to HQ (`hq_srv`) and the other two branch nodes, exposing `v_branch_members_full` (local vertical reconstruction) and `v_network_book_copies` (cross-branch availability search executed directly on a branch node without routing through HQ).
- **Plan Inspection**: `EXPLAIN (VERBOSE)` exposes PostgreSQL `Foreign Scan` operators and the exact `Remote SQL` pushed down to `khi_db`, `lhr_db`, and `isb_db`.
