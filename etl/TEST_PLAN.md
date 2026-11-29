# Test Plan (Phase 2): LibSys + HQ_Library xlsx → LibraryDW

**Stack:** `pytest` + Docker Compose (`docker-compose.test.yml`), Python (`pyodbc` + ODBC Driver 18) orchestrating numbered T-SQL scripts on SQL Server 2022, plus Cube semantic layer.
**Workspace:** synced to Ubuntu WSL at `~/projects/etl`.

---

## 1. Sample Batch & Hand-Worked Expected Results

Fixtures live under `tests/fixtures/` (full derivation in `tests/fixtures/DERIVATION.md`):
- `libsys_t1.sql` / `libsys_t2.sql` — operational `LibSys` T1 state and T2 delta.
- `HQ_Library_T1.xlsx` / `HQ_Library_T2.xlsx` — Excel facility & demographic snapshots (includes whitespace/lowercase/blank cells to exercise cleaning).
- `expected/after_t1.json` / `expected/after_t2.json` — expected row counts, dimension members, SCD2 versions, fact rows, and aggregate fine totals.

### Summary of Expected Warehouse State
| Table / Check | After T1 (`--etl-date 2025-12-31`) | After T2 (`--scd-date 2026-01-01 --etl-date 2026-11-30`) |
|---|---|---|
| `BOOK` | `3` rows (`Baltic Tales`, `Warehouse Patterns`, `Gdansk Mystery`) | `3` rows |
| `LIBRARY_BRANCH` | `2` rows (`Branch 1`: `Medium` / `Workingday (8-20)`, `Branch 2`: `Small` / `Weekend (9-14)`) | `2` rows (`Branch 1` overwritten in place → **`Large`**, SCD1) |
| `LIBRARY_USER` | `4` rows (`CARD0000001..4`, all `IsCurrent = 1`, `ValidTo = 9999-12-31`) | **`7` rows** across `6` cards: `CARD0000002` v1 closed (`ValidTo = 2026-01-01`, `IsCurrent = 0`) + v2 opened (`Higher` / `Employed`, `IsCurrent = 1`), plus new `CARD0000005` & `CARD0000006` (`EducationLevel IS NULL`) |
| `DATE` / `TIME` / `DEBT_STATUS` | Special members (`DATE`: `-1, -2, -3`; `TIME`: `-1` + `1440` mins = `1441`; `DEBT_STATUS`: `3` statuses) | Missing future calendar dates added if needed; `TIME = 1441`, `DEBT_STATUS = 3` |
| `BOOK_BORROWING` | `4` rows (`101..104`, all in Partition 4 `2025`; `103` open with `Id_ReturnDate = -1`, `NULL` durations) | **`7` rows** (`4` in Partition 4, `3` in Partition 5 `2026 Q4`): `103` updated on return (`LoanDurationDays = 70`, `OverdueDays = 40`); `102` linked to `CARD0000002` **v1**, `105` linked to `CARD0000002` **v2** |
| `DEBT` | `2` rows (`102` Settled `3.00 EUR`; `103` Unpaid `30 days -> 9.00 EUR`) | **`4` rows**: `103` updated `Unpaid -> Settled` (`12.00 EUR`, `Outstanding = 0.00`, `ResolutionDays = 41`); new `106` `Unpaid` (`26 days -> 7.80 EUR`); new `107` `Waived` (`0.00 EUR`, `ResolutionDays = 5`) |
| `FLAT_BOOK_BORROWING` | `4` rows (`OutstandingFineEUR` sum = `9.00`, `2` weekend rows) | **`7` rows** (`OutstandingFineEUR` sum = `7.80`, `FineAmountEUR` sum = `22.80`, `3` weekend rows) |

---

## 2. Unit Tests (`tests/unit/`)

| Test | File | Target | Expected Result |
|---|---|---|---|
| `test_size_category_boundaries` | `test_transforms_and_config.py` | `etl.transforms.classify_size_category` | `<150 -> Small`, `150..299.9 -> Medium`, `>=300 -> Large`; invalid `<=0`/`None` raises `ValueError` |
| `test_opening_hours_category_boundaries` | `test_transforms_and_config.py` | `etl.transforms.classify_opening_hours` | `>=40 -> Workingday (8-20)`, `<40 -> Weekend (9-14)`; `<0`/`None` raises `ValueError` |
| `test_clean_branches_dataframe` | `test_transforms_and_config.py` | `etl.transforms.clean_branches_df` | Trims whitespace, deduplicates `BranchID` keeping latest row |
| `test_clean_demographics_dataframe` | `test_transforms_and_config.py` | `etl.transforms.clean_demographics_df` | Upper-cases & trims `UserCardNumber`, deduplicates keeping latest, converts blank/`NaN` to `None` |
| `test_missing_password_rejected` | `test_transforms_and_config.py` | `etl/run_etl.py` CLI | Fails with non-zero exit code when `MSSQL_SA_PASSWORD` is unset |
| `test_no_hardcoded_passwords` | `test_transforms_and_config.py` | `etl/` & `experiments/` source files | Zero hardcoded passwords in `.py` / `.sql` files |
| `test_dim_date_sql_leap_year_and_special_members` | `test_sql_units.py` | `etl/sql/01_dim_date.sql` | Special keys `-1, -2, -3`, leap day `20240229` (`Weekday`), `20251004` (`Weekend`), idempotent rerun |
| `test_dim_time_sql_completeness_and_idempotency` | `test_sql_units.py` | `etl/sql/02_dim_time.sql` | `1441` rows (`-1` + `00:00..23:59`), `Night`/`Morning`/`Afternoon`/`Evening` buckets, idempotent |
| `test_dim_debt_status_sql` | `test_sql_units.py` | `etl/sql/03_dim_debt_status.sql` | `Unpaid`, `Settled`, `Waived` populated idempotently |

---

## 3. End-to-End Tests (`tests/e2e/test_etl_pipeline.py`)

1. `test_initial_load_t1`: runs `etl/run_etl.py` on `libsys_t1` + `HQ_Library_T1.xlsx` (`--etl-date 2025-12-31`); verifies all counts, dimension attributes, fact measures, and totals against `after_t1.json`.
2. `test_incremental_load_t2`: applies `libsys_t2` + `HQ_Library_T2.xlsx` (`--scd-date 2026-01-01 --etl-date 2026-11-30`); verifies SCD1 branch overwrite, SCD2 user closure/opening, open-to-returned borrowing update (`103`), accumulating snapshot debt transition (`Unpaid -> Settled`), and new 2026 facts against `after_t2.json`.
3. `test_point_in_time_scd2_join`: verifies `BorrowID = 102` (`2025-10-15`) links to `CARD0000002` v1 (`Secondary`/`Student`) while `BorrowID = 105` (`2026-10-10`) links to `CARD0000002` v2 (`Higher`/`Employed`).
4. `test_idempotent_rerun`: re-runs T2 with identical arguments and verifies zero row-count or measure changes across every dimension, fact, and flat table.
5. `test_referential_integrity_and_scd2_invariants`: verifies zero orphan FKs, all FK constraints enabled & trusted (`is_not_trusted = 0`), exactly one `IsCurrent = 1` per `UserCardNumber`, and zero overlapping `[ValidFrom, ValidTo)` intervals.
6. `test_flat_table_matches_semantic_view`: verifies `FLAT_BOOK_BORROWING` matches `FLAT_BOOK_BORROWING_VIEW` row-for-row, including derived age/tenure/weekend fields and fine totals.
7. `test_cube_semantic_layer_smoke`: queries Cube REST API (`/cubejs-api/v1/load`) for `book_borrowing.count` (`7`), `debt.total_outstanding_debt` (`7.80`), and `flat_book_borrowing.count` by `user_tenure_group`.
8. `test_verify_script_pass_and_corrupt_detection`: runs `etl/verify.py` and checks exit `0` on valid DW, and non-zero exit when an invariant is deliberately violated (then restores clean state).
9. `test_rejects_abort_on_invalid_source_row`: inserts an invalid borrowing (`ActualReturnDate < BorrowDate`) in `LibSys`, runs `run_etl.py --max-rejects 0`, verifies non-zero exit and logged reason in `dbo.etl_reject`.

---

## 4. Partitioned vs. Non-Partitioned Timing & I/O Experiment (`tests/e2e/test_partitioning_benchmark.py` + `experiments/bench_partitioning.py`)

Designed per your request to measure and explain the performance differences between partitioned and non-partitioned tables:
- **Benchmark workload (`5` matched query pairs):**
  1. `Q1_borrowing_2026_q4` (`dw_sql/06` P4): `BOOK_BORROWING` vs `BOOK_BORROWING_PARTITIONED` filtered to `Id_BorrowDate BETWEEN 20261001 AND 20261231` (partition elimination to Partition `#5`).
  2. `Q2_unpaid_debt_2026` (`dw_sql/06` P5): `DEBT` vs `DEBT_PARTITIONED` filtered to `Id_DebtStatus = 1 AND Id_DebtStartDate >= 20260101` (Partition `#5`).
  3. `Q3_flat_2026_by_genre` (`dw_sql/06` P6): 3-way comparison of `FLAT_BOOK_BORROWING_VIEW` (live 8-table join) vs `FLAT_BOOK_BORROWING` (materialized table) vs `FLAT_BOOK_BORROWING_PARTITIONED` (`BorrowDate >= '2026-01-01'`).
  4. `Q4_full_scan_weekday_weekend` (`dw_sql/05` B3): full-history scan across all years (control query where no partitions can be eliminated).
  5. `Q5_selective_book_lookup`: selective lookup by `Id_Book` without a date filter (demonstrating non-partitioned `IX_BB_Book_BorrowDate` seek vs multi-partition probe).
- **Metrics collected per query variant:**
  - Cold wall-clock latency (`ms`, optional `CHECKPOINT; DBCC DROPCLEANBUFFERS`)
  - Warm median, mean, min, max (`ms`) over alternating runs
  - SQL Server `STATISTICS IO` (`logical_reads`, `scan_count`) and `STATISTICS TIME` (`cpu_ms`, `elapsed_ms`)
  - Partition distribution (`sys.partitions`) and exact `$PARTITION` numbers touched
  - Result-set equality assertion (`results_match == True`)
- **Automated tests (`tests/e2e/test_partitioning_benchmark.py`):**
  1. `test_partitioned_tables_match_non_partitioned`: verifies exact row & measure parity plus `sys.partitions` placement (`4` rows in Partition 4 `2025`, `3` rows in Partition 5 `2026`).
  2. `test_partitioning_timing_experiment_and_report`: runs `experiments/bench_partitioning.py`, verifies JSON + Markdown timing reports (`reports/partitioning_benchmark.json` / `.md`), result equivalence on all 5 query pairs, and partition elimination (`scanned_partition_numbers == [5]`) on `Q1` and `Q2`.
- **Full-scale run:** the same `experiments/bench_partitioning.py` script can also be run after loading the `600k / 1M` generated dataset to compare timings at production-like volume.

---

## 5. Test Environment (`docker-compose.test.yml`)

- `source-db`: SQL Server 2022 Developer (`localhost:14331`) hosting `LibSys`.
- `dw-db`: SQL Server 2022 Developer (`localhost:14332`) hosting `LibraryDW`.
- `etl`: Python 3.12 + Microsoft ODBC Driver 18 + `mssql-tools18` + `pyodbc` + `pandas` + `openpyxl` + `pytest` (`docker/etl.Dockerfile`), mounting the project at `/workspace`.
- `cube`: `cubejs/cube:latest` (`localhost:4001`) reading `LibraryDW` on `dw-db`.
- Teardown: `docker compose -f docker-compose.test.yml down -v`.

---

## 6. Red-State Evidence (Pre-Implementation)

Executed `uv run .agents/skills/dw-etl-engineer/scripts/etl_flow.py test-run --output .etl_red_test.json`:
- **Collected:** `20` tests (`9` unit, `9` e2e, `2` partitioning parity & timing benchmark).
- **Result:** `20 failed, 0 errors` (`returncode: 1`, `green: false`).
- **Failure causes (all expected missing-feature assertions):**
  - `ModuleNotFoundError: No module named 'etl.transforms'` (`4` pure transform/cleaning unit tests)
  - `AssertionError: Missing implementation file: etl/run_etl.py` / `etl/verify.py` / `etl/sql/*.sql` / `experiments/bench_partitioning.py` (`16` CLI, SQL unit, e2e, and benchmark tests)
