# Public Library Network Data Warehouse — ETL Pipeline (`LibraryDW`)

## Architecture Overview
The ETL pipeline extracts data from `LibSys` (operational SQL Server database) and HQ Excel snapshots (`HQ_Library_T1.xlsx`, `HQ_Library_T2.xlsx`) and loads the `LibraryDW` fact constellation (`BOOK_BORROWING` transaction fact + `DEBT` accumulating snapshot fact + `FLAT_BOOK_BORROWING` semantic table + partitioned variants).

- **Orchestrator:** `etl/run_etl.py` (`pyodbc` + ODBC Driver 18) cleans and bulk-stages Excel workbooks into `dbo.stg_*` and executes numbered, set-based T-SQL scripts in `etl/sql/`.
- **Verification:** `etl/verify.py` reconciles row counts, FK trust, SCD2 invariants, flat-table parity, partitioned-table parity, and settled fine totals.
- **Partitioning Benchmark:** `experiments/bench_partitioning.py` benchmarks cold/warm latency, SQL Server `STATISTICS IO` logical reads, CPU time, and `$PARTITION` elimination across partitioned vs. non-partitioned tables.

## One-Command Automated Startup (From Fresh Clone)
```bash
git clone https://github.com/Just-Simon-Dev/etl.git
cd etl
docker compose up --build
```
Once `libsys-sqlserver` and `libsys-cube` pass their healthchecks, `libsys-etl` (`etl/auto_run.py`) automatically runs:
1. Generates `data/HQ_Library_T1.xlsx` & `HQ_Library_T2.xlsx` (if missing) and seeds `LibSys` (`T1`),
2. Runs the Initial ETL load (`T1` → `LibraryDW`),
3. Applies the `T2` operational delta and runs the Incremental ETL load (`T2` → `LibraryDW`),
4. Runs `etl/verify.py` (`15` reconciliation checks → `reports/verify_latest.json`),
5. Runs `experiments/bench_partitioning.py` (`reports/partitioning_benchmark.md`), and
6. Verifies live Cube Semantic Layer queries (`http://localhost:4000`).

## Required Environment Variables (Manual CLI Runs)
```bash
export MSSQL_SA_PASSWORD='YourStrongPassword!'
export SOURCE_HOST=localhost   # default: localhost
export SOURCE_PORT=1433        # default: 1433 (test stack: 14331)
export SOURCE_DB=LibSys
export DW_HOST=localhost       # default: localhost
export DW_PORT=1433            # default: 1433 (test stack: 14332)
export DW_DB=LibraryDW
```

## Running Initial (T1) and Incremental (T2) Loads
```bash
# 1. Initial load (T1) + initialize LibraryDW DDL if missing
uv run python etl/run_etl.py --init-dw --snapshot 1 --etl-date 2024-12-31

# 2. Incremental load (T2)
uv run python etl/run_etl.py --snapshot 2 --scd-date 2025-01-01 --etl-date 2025-12-31

# 3. Obligatory verification against source data
uv run python etl/verify.py --xlsx data/HQ_Library_T2.xlsx --etl-date 2025-12-31 --output reports/verify_t2.json

# 4. Partitioned vs. non-partitioned timing experiment
uv run python experiments/bench_partitioning.py --warmup 2 --repeats 10 --drop-buffers
```

## SQL Pipeline Steps (`etl/sql/`)
| Step | Script | Purpose |
|---|---|---|
| `staging` | `00_staging_and_sequences.sql` | Creates/syncs `seq_*` sequences, `stg_*` staging tables, `etl_reject`, `etl_log`, and `src.*` synonyms |
| `dim_date` | `01_dim_date.sql` | Generates missing calendar dates (`Weekday`/`Weekend`) and special members `-1, -2, -3` |
| `dim_time` | `02_dim_time.sql` | Generates `1,440` clock minutes + `-1` (`Unknown`) |
| `dim_debt_status` | `03_dim_debt_status.sql` | Loads `Unpaid`, `Settled`, `Waived` statuses |
| `dim_book` | `04_dim_book.sql` | Upserts catalogue books joined with primary authors |
| `dim_branch` | `05_dim_branch.sql` | Derives `SizeCategory` and `OpeningHoursCategory` and applies SCD1 overwrites |
| `dim_user` | `06_dim_user_scd2.sql` | Maintains SCD Type 2 `LIBRARY_USER` history (`ValidFrom`, `ValidTo`, `IsCurrent`) |
| `fact_borrowing` | `07_fact_borrowing.sql` | Validates source rows, updates returned borrowings, and inserts new `BOOK_BORROWING` facts |
| `fact_debt` | `08_fact_debt.sql` | Updates accumulating `DEBT` lifecycle milestones and inserts new liabilities |
| `flat_and_partitioned` | `09_flat_and_partitioned.sql` | Rebuilds `FLAT_BOOK_BORROWING` from `FLAT_BOOK_BORROWING_VIEW` and syncs `*_PARTITIONED` tables |
| `constraints_indexes` | `10_constraints_indexes.sql` | Rebuilds disabled indexes, validates & trusts all foreign keys, and updates statistics |
