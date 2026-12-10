# Entity-Relationship Diagram (ERD) — Distributed Library Management System

This diagram illustrates the logical data model alongside how each entity is **replicated**, **horizontally fragmented**, or **vertically fragmented** across the 4-node PostgreSQL 16 cluster (`hq_db`, `khi_db`, `lhr_db`, `isb_db`).

```mermaid
erDiagram
    BRANCHES ||--o{ BOOK_COPIES : "stores copies at (branch_id)"
    BRANCHES ||--o{ MEMBER_CORE : "home branch (home_branch_id)"
    BRANCHES ||--o{ BORROWINGS : "copy branch (copy_branch_id)"
    BRANCHES ||--o{ BORROWINGS : "member branch (member_branch_id)"
    BOOK_CATALOG ||--o{ BOOK_COPIES : "has physical copies (isbn)"
    BOOK_COPIES ||--o{ BORROWINGS : "loaned via (copy_id)"
    MEMBER_CORE ||--|| MEMBER_PRIVATE : "vertical 1:1 split (member_id)"
    MEMBER_CORE ||--o{ BORROWINGS : "borrows (member_id, logical cross-node ref)"

    BRANCHES {
        int branch_id PK "Replicated: HQ master -> KHI/LHR/ISB RO"
        varchar branch_name
        varchar city
        text address
        varchar phone
    }

    BOOK_CATALOG {
        varchar isbn PK "Replicated: HQ master -> KHI/LHR/ISB RO"
        varchar title
        varchar author
        varchar category
        varchar publisher
        int publish_year
    }

    BOOK_COPIES {
        bigint copy_id PK "branch_id * 1000000 + seq"
        varchar isbn FK "-> book_catalog(isbn)"
        int branch_id FK "Horizontal CHECK (branch_id = node)"
        varchar status "available | borrowed | lost"
        varchar shelf_location
    }

    MEMBER_CORE {
        bigint member_id PK "branch_id * 1000000 + seq (Vertical #1)"
        varchar full_name
        int home_branch_id FK "Horizontal CHECK (home_branch_id = node)"
        varchar membership_status "active | suspended | expired"
        date joined_date
    }

    MEMBER_PRIVATE {
        bigint member_id PK "Vertical #2 — Stored ONLY on hq_db"
        varchar email UK
        varchar phone
        text address
        varchar cnic UK
    }

    BORROWINGS {
        bigint borrow_id PK "branch_id * 1000000 + seq"
        bigint copy_id FK "-> local book_copies(copy_id)"
        bigint member_id "Cross-node ref -> member_core(member_id)"
        int member_branch_id FK "-> branches(branch_id)"
        int copy_branch_id FK "Horizontal CHECK (copy_branch_id = node)"
        date borrow_date
        date due_date
        date return_date "NULL while active"
        numeric fine_amount "Rs 10/day overdue"
        varchar status "active | returned | overdue"
    }

    FRAGMENT_MAP {
        varchar fragment_name PK "HQ Metadata Catalog"
        varchar table_name
        varchar fragment_type "horizontal | vertical | replicated"
        text predicate_or_columns
        varchar allocated_node
        text description
    }

    AUDIT_LOG {
        bigserial id PK "Present on every node"
        varchar node "hq_db | khi_db | lhr_db | isb_db"
        varchar action
        text details
        timestamptz created_at
    }
```

## Key Distributed Design Notes

1. **Collision-Free Global Primary Keys**:
   Each branch node generates `BIGINT` IDs using the deterministic formula `(branch_id * 1,000,000 + nextval('<seq>'))`:
   - Karachi (`khi_db`, `branch_id = 1`): `1000001, 1000002, ...`
   - Lahore (`lhr_db`, `branch_id = 2`): `2000001, 2000002, ...`
   - Islamabad (`isb_db`, `branch_id = 3`): `3000001, 3000002, ...`
2. **Vertical Fragmentation (`member_core` + `member_private`)**:
   Sensitive PII (`email`, `phone`, `address`, `cnic`) is isolated on `hq_db.member_private`, while operational profile fields reside at the member's home branch (`member_core`). Reconstruction is performed via PostgreSQL `postgres_fdw` joins (`all_members` on HQ and `v_branch_members_full` on branches).
3. **Cross-Branch Borrowing Allocation Rule**:
   A borrowing record is always stored on the branch node that owns the physical copy (`copy_branch_id`), enforced by `CHECK (copy_branch_id = <branch_id>)`. Because `member_id` may belong to another branch (`member_branch_id <> copy_branch_id`), cross-node referential integrity is enforced atomically by the Two-Phase Commit (2PC) coordinator and verified by the Consistency Checker.
