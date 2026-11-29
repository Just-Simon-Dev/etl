# ETL Plan: LibSys + HQ_Library xlsx → LibraryDW (Task 5, Part I)

## 1. Requirements extracted
| Source | Requirement |
|---|---|
| Task5 Instruction.pdf | Proper architecture; **Python scripts running T-SQL**; **initial and incremental** ETL; documentation covering architecture, calendar/time generation, dimension loads (special focus on SCD2), fact loads, and flat tables with measures; obligatory verification on generated source data; ETL development process report (prompts, environment/models, extra verification). Deliverables: scripts archive, `ETLDocumentation.pdf`, `ETLProcessDocumentation.pdf`. |
| Relational design report (DW) | Constellation: `BOOK_BORROWING`, `DEBT`; dimensions `BOOK`, `LIBRARY_BRANCH`, `LIBRARY_USER` (SCD2), `DATE`, `TIME`, `DEBT_STATUS`; special members: DATE `-1` Not Yet Returned, `-2` Not Yet Settled, `-3` Unknown; TIME `-1` Unknown. Branch attributes use SCD1. |
| DW_Instruction_2 | T2 = T1 + new fact rows + ≥1 dimension change; business keys shared by both sources. |
| Semantic layer report / `dw_sql/03` | Flat table `FLAT_BOOK_BORROWING` (populated from `FLAT_BOOK_BORROWING_VIEW`) with analytical measures; `DEBT` is an accumulating snapshot updated across lifecycle milestones; `OpeningHoursCategory` labels are `Workingday (8-20)` and `Weekend (9-14)`. |
| Design report §4 | Source-to-target mapping (applied in Section 4 below). |

## 2. Sources and extraction
| Source | Type | Access | Content |
|---|---|---|---|
| `LibSys` | SQL Server (relational) | Docker container; read via **linked server** (separate containers) or 3-part name (same instance) | `Book`, `Author`, `BookAuthor`, `LibraryBranch`, `UserAccount`, `Borrowing`, `DebtRecord` |
| `HQ_Library_T1.xlsx`, `HQ_Library_T2.xlsx` | Excel | Python (`pandas`/`openpyxl`) bulk-loads sheets via `pyodbc` (`fast_executemany`) into **staging tables** `stg_Branches_Info` and `stg_User_Demographics` in `LibraryDW` | `Branches_Info` (`BranchID`, `BranchName`, `Address`, `PostalCode`, `UsableArea`, `WeeklyOpeningHours`), `User_Demographics` (`UserCardNumber`, `YearOfBirth`, `Gender`, `EducationLevel`, `EmploymentStatus`) |

- **T1 (initial load):** 600k borrowings, 10k users, 20 branches (`UsableArea = 200`, `WeeklyOpeningHours = 40`).
- **T2 (incremental load):** +400k borrowings, +2k new users, all 20 branches grow to `UsableArea = 300` (`Medium` → `Large`, SCD1 overwrite), and the first ~101 users get `EducationLevel = 'Higher'` (producing SCD2 versions for users whose T1 value differed).
- `HQ_Library_Schema.xlsx` is an empty schema template and is ignored by the ETL.
- Snapshot selection in CLI: `--snapshot 1|2` (selects the xlsx snapshot) and optional `--from` / `--to` date window.

## 3. Cleaning rules (T-SQL, in staging)
- Trim whitespace on strings; normalize `UserCardNumber` to upper-case; deduplicate xlsx staging rows by business key (keep latest, log duplicates).
- Orphan / invalid source rows: borrowings referencing missing user/book/branch, `ActualReturnDate < BorrowDate`, or `Settled` debt with `NULL` `FineAmount` are written to `dbo.etl_reject` with reason; the run aborts if rejects exceed `--max-rejects` (default `0`).
- Blank Excel demographic cells become SQL `NULL` (nullable in `LIBRARY_USER`).

## 4. Transformations and target loads (execution order)
1. **Surrogate key sequences:** `SEQUENCE` objects (`seq_book`, `seq_branch`, `seq_user`, `seq_debt_status`) generate artificial integer surrogate keys (`Id_*`).
2. **DATE** – calendar range covering `MIN(source dates)` to `MAX(source dates) + 2 years`, `Id_Date = YYYYMMDD`, `WorkingDay` (`Weekday` Mon–Fri / `Weekend` Sat–Sun, matching `dw_sql/03`), plus special members `-1` (`Not Yet Returned`), `-2` (`Not Yet Settled`), `-3` (`Unknown`). Inserts missing dates only.
3. **TIME** – 1,440 clock minutes (`Id_Time = HHMM`), `TimeOfDay` buckets, plus `-1` (`Unknown`). Inserts missing rows only.
4. **DEBT_STATUS** – distinct status values (`Unpaid`, `Settled`, `Waived`), inserts missing rows only.
5. **BOOK** – `Book ⨝ BookAuthor ⨝ Author`, `PublishingYear` cast to `VARCHAR(4)`, `AuthorFullName = FirstName + ' ' + LastName`. `MERGE` on `BookID` (SCD1 update if changed, insert with `NEXT VALUE FOR seq_book` if new).
6. **LIBRARY_BRANCH (SCD1)** – `LibSys.LibraryBranch` (`BranchName`, `District`) joined with `stg_Branches_Info` (`Address`, `PostalCode`, `UsableArea`, `WeeklyOpeningHours`):
   - `SizeCategory`: `< 150` → `'Small'`, `< 300` → `'Medium'`, `>= 300` → `'Large'`.
   - `OpeningHoursCategory`: `>= 40` → `'Workingday (8-20)'`, `< 40` → `'Weekend (9-14)'`.
   - `MERGE` on `BranchName` / `BranchID`: overwrites changed attributes in place (SCD1).
7. **LIBRARY_USER (SCD2)** – `LibSys.UserAccount` joined with `stg_User_Demographics` on `UserCardNumber`:
   - New user → insert with `ValidFrom = RegistrationDate`, `ValidTo = '9999-12-31'`, `IsCurrent = 1` (`'9999-12-31'` preserves the `ValidFrom <= D < ValidTo` point-in-time join and `NOT NULL` DDL constraint).
   - Existing current user whose tracked demographics (`YearOfBirth`, `Gender`, `EducationLevel`, `EmploymentStatus`) changed → expire current row (`ValidTo = @ETLDate`, `IsCurrent = 0`) and insert new row (`ValidFrom = @ETLDate`, `ValidTo = '9999-12-31'`, `IsCurrent = 1`).
   - Unchanged user → no action.
8. **BOOK_BORROWING (fact)** – `MERGE` / insert+update from `LibSys.Borrowing`:
   - Resolves `Id_BorrowDate`, `Id_DueDate`, `Id_ReturnDate` (`-1` when `ActualReturnDate IS NULL`), `Id_Book`, `Id_Branch`, and point-in-time `Id_User` (`ValidFrom <= BorrowDate AND BorrowDate < ValidTo`).
   - `LoanDurationDays = DATEDIFF(day, BorrowDate, ActualReturnDate)` (`NULL` while open); `OverdueDays = CASE WHEN ActualReturnDate IS NULL THEN NULL WHEN ActualReturnDate > ExpectedReturnDate THEN DATEDIFF(day, ExpectedReturnDate, ActualReturnDate) ELSE 0 END`.
   - Inserts new `BorrowID` rows; updates previously open `BorrowID` rows when `ActualReturnDate` becomes populated in a later load. Any unresolved FK aborts and rolls back the transaction.
9. **DEBT (accumulating snapshot fact)** – `MERGE` from `LibSys.DebtRecord ⨝ Borrowing`:
   - `Id_DebtStartDate` = `DATEADD(day, 1, ExpectedReturnDate)`; `Id_ReturnDate` (`-1` if unreturned); `Id_NotificationDate` / `Id_NotificationTime`; `Id_SettlementDate` (`-2` if null) / `Id_SettlementTime` (`-1` if null); `Id_User` effective at debt start date; `Id_DebtStatus`.
   - `OverdueDays = DATEDIFF(day, ExpectedReturnDate, COALESCE(ActualReturnDate, @ETLDate))`.
   - `Unpaid`: `SettledFineEUR = NULL`, `FineAmountEUR = OverdueDays * 0.30`, `OutstandingFineEUR = OverdueDays * 0.30`.
   - `Settled`: `SettledFineEUR = FineAmount`, `FineAmountEUR = FineAmount`, `OutstandingFineEUR = 0.00`.
   - `Waived`: `SettledFineEUR = COALESCE(FineAmount, 0.00)`, `FineAmountEUR = 0.00`, `OutstandingFineEUR = 0.00`.
   - `ResolutionDays = DATEDIFF(day, CAST(NotificationSendDate AS DATE), CAST(SettlementDate AS DATE))` when settled, else `NULL`.
   - Existing `BorrowID` rows are updated across lifecycle milestones (return, settlement, status change, accrued unpaid overdue days).
10. **FLAT_BOOK_BORROWING** – rebuilt from `dbo.FLAT_BOOK_BORROWING_VIEW`.
11. **Partitioned tables & indexes/constraints** – refreshes `BOOK_BORROWING_PARTITIONED`, `DEBT_PARTITIONED`, and `FLAT_BOOK_BORROWING_PARTITIONED` (when created by `dw_sql/04`) so partitioned vs. non-partitioned tables hold identical data; disables/rebuilds nonclustered indexes and re-validates FKs (`WITH CHECK CHECK CONSTRAINT ALL`).

## 5. Architecture & project location
Project directory in Ubuntu WSL: `~/projects/etl` (replaces broken `scripts/init_db.sh`).
```
~/projects/etl/
  dw_sql/               # 01 schema (+ sequences), 03 flat view/table, 04 partitions & indexes, 05-06 queries (02 sample data unused by ETL)
  etl/
    run_etl.py          # Python CLI orchestrator (pyodbc + ODBC Driver 18): loads xlsx -> stg_*, runs numbered T-SQL scripts, logs to etl_log
    verify.py           # Obligatory reconciliation & data quality verification against LibSys + xlsx
    sql/
      00_staging_and_sequences.sql
      01_dim_date.sql
      02_dim_time.sql
      03_dim_debt_status.sql
      04_dim_book.sql
      05_dim_branch.sql
      06_dim_user_scd2.sql
      07_fact_borrowing.sql
      08_fact_debt.sql
      09_flat_and_partitioned.sql
      10_constraints_indexes.sql
  experiments/          # Partitioned vs non-partitioned query timing benchmark (designed in Phase 2)
```
All credentials and connection parameters come from environment variables (`MSSQL_SA_PASSWORD`, `SOURCE_HOST`, `DW_HOST`, etc.) — nothing hardcoded.

## 6. Initial vs incremental load & idempotency
- **Initial (`T1`):** loads empty `LibraryDW` from `LibSys` (T1 state) + `HQ_Library_T1.xlsx`.
- **Incremental (`T2`):** runs the exact same set-based T-SQL scripts on `LibSys` (T2 state) + `HQ_Library_T2.xlsx`: inserts only missing keys, overwrites SCD1 branch changes, closes/opens SCD2 user versions, updates returned borrowings and accumulating debt milestones.
- **Idempotency:** re-running the same snapshot with the same `--etl-date` produces zero new rows and zero attribute mutations.

## 7. Verification & deliverables
- `etl/verify.py`: verifies source-vs-DW row counts, zero orphan FKs, trusted constraints, single `IsCurrent = 1` and non-overlapping `[ValidFrom, ValidTo)` per `UserCardNumber`, expected SCD2 version counts after T2, measure sums, and flat/partitioned parity.
- Partitioned vs. non-partitioned query performance experiment (to be specified in Phase 2).
- Task 5 deliverables: ETL scripts archive, `ETLDocumentation.pdf`, `ETLProcessDocumentation.pdf`.

## 8. Confirmed decisions
1. Keep `dw_sql/01`, `03`, `04` as DW DDL; ignore `02_populate_sample_data.sql` during ETL; include a partitioned vs. non-partitioned timing experiment in Phase 2.
2. `LIBRARY_USER.ValidTo` uses `'9999-12-31'` for current rows (`IsCurrent = 1`) and `@ETLDate` when closed.
3. `LIBRARY_BRANCH` categories: `Small` (`<150`), `Medium` (`<300`), `Large` (`>=300`); opening hours: `Workingday (8-20)` (`>=40`), `Weekend (9-14)` (`<40`).
4. `DEBT` rows are updated in place across lifecycle milestones (`MERGE`).
5. Surrogate keys (`Id_*`) use T-SQL `SEQUENCE` objects.
6. No junk dimension exists in the schema, and none will be mentioned.
7. Python connects via `pyodbc`, and the project lives in Ubuntu WSL under `~/projects/etl`.
8. `scripts/init_db.sh` is replaced by `etl/run_etl.py`.
