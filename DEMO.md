# Classroom Presentation & Demo Script (`DEMO.md`)

Follow this click-by-click flow (~6 minutes) to present every Distributed Database Administration concept live to your instructor.

---

## Pre-Flight Check (Before Presenting)

```bash
docker compose up -d
python setup.py
python app.py
```

Open **http://localhost:5000** in your browser. Confirm all 4 pills in the top-right header (`HQ`, `KHI`, `LHR`, `ISB`) are **green**.

---

## Step 1: Cluster Health & Overview (`Dashboard`)

1. Start on **Dashboard** (`/`).
2. Point out the **4 PostgreSQL 16 Node Health cards** (`hq_db:5430`, `khi_db:5431`, `lhr_db:5432`, `isb_db:5433`), showing live latency, `WAL: logical`, and `2PC: 20` (`max_prepared_transactions`).
3. Highlight the **Loans per Branch** bar chart (showing total, active, and 2PC cross-branch loans) and the **Recent Distributed Activity Feed** (unioned from `audit_log` across all 4 nodes).
4. Optional: click the **Moon/Sun** button in the top right to showcase Dark/Light mode.

---

## Step 2: Fragmentation & Allocation (`DBA Console`)

1. Click **DBA Console** in the sidebar.
2. On the **Fragmentation** tab, show the 4 node cards with live row counts directly queried from each container (`khi_db`, `lhr_db`, `isb_db` each hold 20 members and 30 copies; `hq_db` holds 60 `member_private` rows and 0 copies/borrowings).
3. Scroll to the **Table Fragmentation Matrix** showing Horizontal (`CHECK (branch_id = 1|2|3)`), Vertical (`member_private` on HQ), and Replicated (`branches`, `book_catalog`) rules.
4. Click the **Allocation (`fragment_map`)** tab to display the live catalog table stored on `hq_db` and filter by `horizontal`, `vertical`, and `replicated`.

---

## Step 3: Live Logical Replication Demo (`DBA Console -> Replication`)

1. Click the **Replication & Live Demo** tab.
2. Point out `Native PostgreSQL 16 Logical Replication (ACTIVE)` reading `pg_stat_replication` on HQ and `pg_stat_subscription` on each branch (`Lag: 0 B`).
3. On the right panel (**Live Replication Demo: Add Book at HQ**), keep the pre-filled ISBN/Title (or type your instructor's name as the book title!) and click **Insert on HQ & Watch Propagation**.
4. Watch the **Propagation Tracker** light up green across `hq_db`, `khi_db`, `lhr_db`, and `isb_db` automatically within milliseconds!

---

## Step 4: Vertical & Horizontal Member Fragmentation (`Members`)

1. Click **Members** in the sidebar.
2. Click **Register Member (2PC)**, choose **Karachi (`khi_db`)**, enter a name, email, phone, CNIC, and address, and click **Register via 2PC**.
3. Show the animated **Two-Phase Commit** step log writing `member_core` on `khi_db` and `member_private` on `hq_db`.
4. Close the modal, filter by **Karachi**, and click the newly registered member row to open the **Reconstructed Member Profile** showing exact field-level provenance (`khi_db.member_core` vs `hq_db.member_private`).

---

## Step 5: Cross-Branch Availability Search (`Books & Catalog`)

1. Click **Books & Catalog** in the sidebar.
2. Point out the per-branch availability badges (`KHI`, `LHR`, `ISB`) on every book row.
3. Click the globe icon (**Find Across Branches**) on any book (or click **Find Across Branches (FDW)** at the top).
4. Change **Execute Query On Node** to `khi_db (Karachi)` and click **Search Network** — explain that `khi_db` directly queries `lhr_db` and `isb_db` via `postgres_fdw` without going through HQ!

---

## Step 6: Two-Phase Commit (2PC) Commit & Failure Rollback (`Borrow / Return` & `DBA Console`)

1. Click **Borrow / Return** in the sidebar.
2. Select a **Karachi member** and an available **Lahore copy**. Notice the routing badge automatically switches to **CROSS-BRANCH 2PC** (try selecting a Karachi copy first to show it switches to **LOCAL ACID TX**).
3. Click **Execute Borrow Transaction** and watch the animated **Phase 1 (`SELECT FOR UPDATE` -> `PREPARE TRANSACTION`)** and **Phase 2 (`COMMIT PREPARED`)** trace across `lhr_db` and `khi_db`.
4. Now go to **DBA Console -> Transactions (2PC)**.
5. Flip the **Simulate Failure on Participant #2 (PREPARE Stage)** toggle **ON** (red), or click **Force 2PC Failure & Rollback Demo**.
6. Watch the live trace show:
   - `lhr_db`: `PREPARE TRANSACTION` succeeds
   - `khi_db`: `SIMULATED_FAILURE` triggers before prepare
   - Coordinator automatically executes `ROLLBACK PREPARED` on `lhr_db`
   - **In-Doubt Prepared Transactions (`pg_prepared_xacts`)** remains at **0**!
7. Turn the **Simulate Failure** toggle back **OFF**.

---

## Step 7: Centralized Distributed Reports & `EXPLAIN (VERBOSE)` (`Central Reports`)

1. Click **Central Reports** in the sidebar.
2. Click through the 6 tabs (**Branch Inventory**, **Active Borrowings**, **Overdue & Fines (Rs 10/day)**, **Most Borrowed**, **Members & Top Borrowers**, **Cross-Branch Activity**).
3. Click **EXPLAIN (VERBOSE)** and highlight the indigo **`Foreign Scan`** lines and emerald **`Remote SQL`** pushdowns sent to `khi_db`, `lhr_db`, and `isb_db`.
4. Click **Export CSV** to demonstrate instant report download.

---

## Step 8: Distributed Consistency Checker & Automated Tests

1. Go to **DBA Console -> Consistency Checker** and click **Run Consistency Checks**.
2. Show the green **PASS — 10 / 10 Consistency Checks Passed** banner, and expand one replicated table check to reveal matching **MD5 checksums** across all 4 PostgreSQL nodes.
3. Optionally run `pytest -v` in the terminal to prove all 12 automated distributed tests (including CHECK constraint rejections and concurrent double-borrow prevention) pass!
