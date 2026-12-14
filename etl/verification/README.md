# LibraryDW ETL Verification Guardrails (Levels 1–6)

Automated static AST (`sqlfluff`, `tsql` dialect) and Docker sandbox verification suite for the Public Library Network Data Warehouse (`LibraryDW`).

## Quick Start

### 1. Run Static Code Verification Only (Levels 1–5, no Docker needed)
```bash
python -m etl.verification static --partitioned
```

### 2. Run Full Verification Suite (Levels 1–6) via Dedicated Verification Compose
```bash
MSSQL_SA_PASSWORD='YourStrong!Pass2026' docker compose -f docker-compose.verify.yml up --build --abort-on-container-exit verifier
```

### 3. Select Individual Levels or Check a Modified Copy (`--etl-dir`)
```bash
python -m etl.verification syntax
python -m etl.verification schema --partitioned
python -m etl.verification security
python -m etl.verification data-quality
python -m etl.verification business
python -m etl.verification output
python -m etl.verification static --etl-dir path/to/sql-copy
```

## Status Codes
| Result | Exit Code | Meaning |
|---|---|---|
| `[PASS]` | `0` | All checks passed with zero `REVIEW` items. |
| `[FAIL]` | `1` | At least one syntax, schema, security, data-quality, business, or output error was found. |
| `[REVIEW]` | `2` | Zero `FAIL`s, at least one runtime-dependent construct (e.g., `QUOTENAME` index rebuild `EXEC`) requires human review. |

## Overview of Verification Levels
- **Level 1 (`level1_syntax.py`):** Validates T-SQL grammar of all `etl/sql/*.sql` scripts and static `EXEC` fragments via SQLFluff (`tsql`).
- **Level 2 (`level2_schema.py`):** Builds an offline catalog from `scripts/create_schema.sql` (`LibSys` + `src.*` synonyms), `dw_sql/01,03,04.sql`, staging tables, and `#temp` projections; checks table existence, aliased columns, `UPDATE SET` targets, and `INSERT` arity.
- **Level 3 (`level3_security.py`):** Enforces per-script write-target whitelists, read-only `src.*` boundary, bans on `DELETE`/`MERGE`/`GRANT` and permanent-table `DROP`/`SELECT INTO`/`ALTER`, and detects raw template SQL injection (`{{...}}` / `$(...)`).
- **Level 4 (`level4_quality.py`):** Verifies duplicate-preventing `NOT EXISTS` filters on dimension/fact `INSERT`s and locks `UPDATE`s on SCD Type 2 `dbo.LIBRARY_USER` strictly to closure metadata (`IsCurrent`, `ValidTo`).
- **Level 5 (`level5_business.py` + `rules.json`):** Matches 16 declarative `LibraryDW` business rules (`B01`–`B16`) against normalized T-SQL token trees and `INSERT` column mappings.
- **Level 6 (`level6_output.py`):** Executes **Batch 1 (`T1`) → Batch 2 (`T2`) → Batch 2 Replay** against isolated SQL Server containers (`docker-compose.verify.yml`) and compares loaded rows against hand-derived expected tuples.

## Single-Bug Exercises (`--etl-dir`)
Copy `etl/sql` to a temporary folder (`cp -r etl/sql etl-copy`), inject one defect, and run the corresponding level:

| Level | Sample Mutation in `etl-copy/` | Command |
|---|---|---|
| **L1 — Syntax** | Delete closing `)` in `04_dim_book.sql` `INSERT` column list | `python -m etl.verification syntax --etl-dir etl-copy` |
| **L2 — Schema** | Rename `SizeCategory` → `SizeCategry` in `05_dim_branch.sql` | `python -m etl.verification schema --partitioned --etl-dir etl-copy` |
| **L3 — Security** | Replace `TRUNCATE TABLE` with `DELETE FROM` in `09_flat_and_partitioned.sql` | `python -m etl.verification security --etl-dir etl-copy` |
| **L4 — Quality** | Remove `WHERE NOT EXISTS (...)` in `07_fact_borrowing.sql` | `python -m etl.verification data-quality --etl-dir etl-copy` |
| **L5 — Business** | Change `UsableArea < 150` → `< 160` in `05_dim_branch.sql` | `python -m etl.verification business --etl-dir etl-copy` |
| **L6 — Output** | Change `ORDER BY u.ValidFrom DESC` → `ASC` in `etl/sql/07_fact_borrowing.sql` (then revert) | `python -m etl.verification output` |
