#!/usr/bin/env python3
"""CLI orchestrator for Public Library Network Data Warehouse ETL (LibSys + xlsx -> LibraryDW)."""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pyodbc

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.db import DbSettings, connect_dw, connect_source, execute_sql_script, load_db_settings  # noqa: E402
from etl.transforms import clean_branches_df, clean_demographics_df  # noqa: E402

SQL_DIR = Path(__file__).resolve().parent / "sql"

SOURCE_TABLES: dict[str, str] = {
    "Book": """
        CREATE TABLE dbo.stg_src_Book (
            IDBook INT NOT NULL PRIMARY KEY,
            ISBN VARCHAR(20) NOT NULL,
            Title VARCHAR(100) NOT NULL,
            Genre VARCHAR(30) NOT NULL,
            PublishingYear INT NOT NULL
        )
    """,
    "Author": """
        CREATE TABLE dbo.stg_src_Author (
            IDAuthor INT NOT NULL PRIMARY KEY,
            FirstName VARCHAR(30) NOT NULL,
            LastName VARCHAR(40) NOT NULL
        )
    """,
    "BookAuthor": """
        CREATE TABLE dbo.stg_src_BookAuthor (
            FKBook INT NOT NULL,
            FKAuthor INT NOT NULL,
            PRIMARY KEY (FKBook, FKAuthor)
        )
    """,
    "LibraryBranch": """
        CREATE TABLE dbo.stg_src_LibraryBranch (
            IDBranch INT NOT NULL PRIMARY KEY,
            BranchName VARCHAR(50) NOT NULL,
            District VARCHAR(40) NOT NULL
        )
    """,
    "UserAccount": """
        CREATE TABLE dbo.stg_src_UserAccount (
            UserCardNumber VARCHAR(15) NOT NULL PRIMARY KEY,
            FirstName VARCHAR(30) NOT NULL,
            LastName VARCHAR(40) NOT NULL,
            RegistrationDate DATE NOT NULL,
            UserStatus VARCHAR(15) NOT NULL
        )
    """,
    "Borrowing": """
        CREATE TABLE dbo.stg_src_Borrowing (
            IDBorrow INT NOT NULL PRIMARY KEY,
            FKUserCard VARCHAR(15) NOT NULL,
            FKBook INT NOT NULL,
            FKBranch INT NOT NULL,
            BorrowDate DATE NOT NULL,
            ExpectedReturnDate DATE NOT NULL,
            ActualReturnDate DATE NULL,
            FKLibrarianID VARCHAR(11) NOT NULL
        )
    """,
    "DebtRecord": """
        CREATE TABLE dbo.stg_src_DebtRecord (
            IDDebt INT NOT NULL PRIMARY KEY,
            FKBorrow INT NOT NULL,
            FineAmount DECIMAL(10,2) NULL,
            DebtStatus VARCHAR(15) NOT NULL,
            NotificationSendDate DATETIME NOT NULL,
            SettlementDate DATETIME NULL
        )
    """,
}

ORDERED_STEPS: list[tuple[str, str]] = [
    ("staging", "00_staging_and_sequences.sql"),
    ("dim_date", "01_dim_date.sql"),
    ("dim_time", "02_dim_time.sql"),
    ("dim_debt_status", "03_dim_debt_status.sql"),
    ("dim_book", "04_dim_book.sql"),
    ("dim_branch", "05_dim_branch.sql"),
    ("dim_user", "06_dim_user_scd2.sql"),
    ("fact_borrowing", "07_fact_borrowing.sql"),
    ("fact_debt", "08_fact_debt.sql"),
    ("flat_and_partitioned", "09_flat_and_partitioned.sql"),
    ("constraints_indexes", "10_constraints_indexes.sql"),
]


def _try_linked_server(settings: DbSettings, dw_conn: pyodbc.Connection) -> bool:
    if settings.source_host.lower() in ("localhost", "127.0.0.1"):
        return False
    cur = dw_conn.cursor()
    datasrc = f"{settings.source_host},{settings.source_port}"
    for provider, provstr in (
        ("MSOLEDBSQL19", "Encrypt=Optional;TrustServerCertificate=yes;"),
        ("MSOLEDBSQL", "TrustServerCertificate=yes;"),
        ("SQLNCLI11", ""),
    ):
        try:
            cur.execute(
                """
                IF EXISTS (SELECT 1 FROM sys.servers WHERE name = N'LIBSYS_LINK')
                    EXEC master.dbo.sp_dropserver @server = N'LIBSYS_LINK', @droplogins = 'droplogins';
                """
            )
            cur.execute(
                "EXEC master.dbo.sp_addlinkedserver @server = N'LIBSYS_LINK', @srvproduct = N'', "
                "@provider = ?, @datasrc = ?, @provstr = ?;",
                (provider, datasrc, provstr),
            )
            cur.execute(
                "EXEC master.dbo.sp_addlinkedsrvlogin @rmtsrvname = N'LIBSYS_LINK', @useself = N'False', "
                "@locallogin = NULL, @rmtuser = ?, @rmtpassword = ?;",
                (settings.user, settings.password),
            )
            cur.execute(f"SELECT TOP 1 1 FROM [LIBSYS_LINK].[{settings.source_db}].[dbo].[Book]")
            cur.fetchone()
            return True
        except pyodbc.Error:
            continue
    return False


def _mirror_source_tables(settings: DbSettings, dw_conn: pyodbc.Connection) -> None:
    dw_cur = dw_conn.cursor()
    dw_cur.fast_executemany = True
    with connect_source(settings) as src_conn:
        src_cur = src_conn.cursor()
        for tbl, ddl in SOURCE_TABLES.items():
            dw_cur.execute(f"IF OBJECT_ID('dbo.stg_src_{tbl}', 'U') IS NULL {ddl} ELSE TRUNCATE TABLE dbo.stg_src_{tbl};")
            src_cur.execute(f"SELECT * FROM dbo.{tbl}")
            cols = [d[0] for d in src_cur.description]
            placeholders = ", ".join("?" for _ in cols)
            col_list = ", ".join(cols)
            insert_sql = f"INSERT INTO dbo.stg_src_{tbl} ({col_list}) VALUES ({placeholders})"
            while True:
                batch = src_cur.fetchmany(10_000)
                if not batch:
                    break
                dw_cur.executemany(insert_sql, [tuple(r) for r in batch])


def _configure_source_synonyms(settings: DbSettings, dw_conn: pyodbc.Connection) -> str:
    cur = dw_conn.cursor()
    if settings.same_instance:
        target_prefix = f"[{settings.source_db}].[dbo]"
        mode = "same_instance_3part"
    elif _try_linked_server(settings, dw_conn):
        target_prefix = f"[LIBSYS_LINK].[{settings.source_db}].[dbo]"
        mode = "linked_server"
    else:
        _mirror_source_tables(settings, dw_conn)
        target_prefix = "[dbo]"
        mode = "staged_extract"

    for tbl in SOURCE_TABLES:
        target_obj = f"{target_prefix}.[stg_src_{tbl}]" if mode == "staged_extract" else f"{target_prefix}.[{tbl}]"
        cur.execute(
            f"IF OBJECT_ID('src.{tbl}', 'SN') IS NOT NULL DROP SYNONYM src.{tbl}; "
            f"CREATE SYNONYM src.{tbl} FOR {target_obj};"
        )
    return mode


def _stage_excel_sheets(xlsx_path: Path, dw_conn: pyodbc.Connection) -> tuple[int, int]:
    if not xlsx_path.exists():
        raise FileNotFoundError(f"Excel source file not found: {xlsx_path}")

    raw_branches = pd.read_excel(xlsx_path, sheet_name="Branches_Info")
    raw_demo = pd.read_excel(xlsx_path, sheet_name="User_Demographics")

    branches_df = clean_branches_df(raw_branches)
    demo_df = clean_demographics_df(raw_demo)

    cur = dw_conn.cursor()
    cur.fast_executemany = True

    branch_rows = [
        (
            int(r["BranchID"]),
            str(r["BranchName"]),
            str(r["Address"]),
            str(r["PostalCode"]),
            float(r["UsableArea"]),
            float(r["WeeklyOpeningHours"]),
        )
        for r in branches_df.to_dict(orient="records")
    ]
    if branch_rows:
        cur.executemany(
            "INSERT INTO dbo.stg_Branches_Info "
            "(BranchID, BranchName, Address, PostalCode, UsableArea, WeeklyOpeningHours) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            branch_rows,
        )

    demo_rows = [
        (
            r["UserCardNumber"],
            r["YearOfBirth"],
            r["Gender"],
            r["EducationLevel"],
            r["EmploymentStatus"],
        )
        for r in demo_df.to_dict(orient="records")
    ]
    if demo_rows:
        cur.executemany(
            "INSERT INTO dbo.stg_User_Demographics "
            "(UserCardNumber, YearOfBirth, Gender, EducationLevel, EmploymentStatus) "
            "VALUES (?, ?, ?, ?, ?)",
            demo_rows,
        )

    return len(branch_rows), len(demo_rows)


def _log_step(
    dw_conn: pyodbc.Connection,
    run_id: uuid.UUID,
    step_name: str,
    started_at: datetime,
    rows_affected: int | None,
    status: str,
    message: str | None = None,
) -> None:
    try:
        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
        dw_conn.cursor().execute(
            "INSERT INTO dbo.etl_log (RunID, StepName, StartedAt, FinishedAt, RowsAffected, Status, Message) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (str(run_id), step_name, started_at, finished_at, rows_affected, status, (message or "")[:500]),
        )
    except pyodbc.Error:
        pass


def _init_dw_if_requested(settings: DbSettings, clean_dw: bool) -> None:
    with connect_dw(settings, database="master") as master_conn:
        cur = master_conn.cursor()
        cur.execute("SELECT CASE WHEN DB_ID(?) IS NULL THEN 0 ELSE 1 END", (settings.dw_db,))
        exists = bool(cur.fetchone()[0])
        if clean_dw and exists:
            cur.execute(
                f"ALTER DATABASE [{settings.dw_db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
                f"DROP DATABASE [{settings.dw_db}];"
            )
            exists = False
        if not exists:
            for ddl_name in (
                "01_create_dw_schema.sql",
                "03_flat_tables_and_views.sql",
                "04_partitioning_and_indexes.sql",
            ):
                execute_sql_script(master_conn, ROOT / "dw_sql" / ddl_name)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--xlsx", type=Path, help="Path to HQ_Library_T1.xlsx or HQ_Library_T2.xlsx")
    p.add_argument("--snapshot", type=int, choices=(1, 2), help="Shortcut for data/HQ_Library_T{1|2}.xlsx")
    p.add_argument("--data-dir", type=Path, default=ROOT / "data", help="Directory containing HQ_Library_T*.xlsx")
    p.add_argument("--etl-date", default=date.today().isoformat(), help="ETL reference date YYYY-MM-DD")
    p.add_argument("--scd-date", default=None, help="Effective date YYYY-MM-DD for SCD2 user transitions (defaults to --etl-date)")
    p.add_argument("--max-rejects", type=int, default=0, help="Maximum tolerated source rejects before aborting (default: 0)")
    p.add_argument("--steps", default=None, help="Comma-separated subset of step names to execute")
    p.add_argument("--init-dw", action="store_true", help="Initialize LibraryDW schema from dw_sql/01,03,04 if missing")
    p.add_argument("--clean-dw", action="store_true", help="Drop and recreate LibraryDW schema before loading")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        settings = load_db_settings()
    except Exception as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    xlsx_path = args.xlsx
    if xlsx_path is None:
        snap = args.snapshot or 1
        xlsx_path = args.data_dir / f"HQ_Library_T{snap}.xlsx"

    # Validate ISO dates early
    etl_date_str = date.fromisoformat(args.etl_date).isoformat()
    scd_date_str = date.fromisoformat(args.scd_date).isoformat() if args.scd_date else etl_date_str

    selected_names: set[str] | None = None
    if args.steps:
        selected_names = {s.strip() for s in args.steps.split(",") if s.strip()}
        valid_names = {name for name, _ in ORDERED_STEPS}
        unknown = selected_names - valid_names
        if unknown:
            print(f"Unknown --steps: {sorted(unknown)}. Valid: {[n for n, _ in ORDERED_STEPS]}", file=sys.stderr)
            return 1

    run_id = uuid.uuid4()
    variables = {
        "RUN_ID": str(run_id),
        "ETL_DATE": etl_date_str,
        "SCD_DATE": scd_date_str,
        "MAX_REJECTS": str(args.max_rejects),
    }

    try:
        if args.init_dw or args.clean_dw:
            _init_dw_if_requested(settings, clean_dw=args.clean_dw)

        with connect_dw(settings) as dw_conn:
            for step_name, sql_file in ORDERED_STEPS:
                if selected_names is not None and step_name not in selected_names:
                    continue

                t0 = datetime.now(timezone.utc).replace(tzinfo=None)
                try:
                    rows = execute_sql_script(dw_conn, SQL_DIR / sql_file, variables=variables)
                    msg = sql_file
                    if step_name == "staging":
                        mode = _configure_source_synonyms(settings, dw_conn)
                        n_br, n_usr = _stage_excel_sheets(xlsx_path, dw_conn)
                        rows = n_br + n_usr
                        msg = f"{sql_file} | source={mode} | staged branches={n_br}, demographics={n_usr}"
                    _log_step(dw_conn, run_id, step_name, t0, rows, "SUCCESS", msg)
                    print(f"[OK] {step_name} ({msg})")
                except Exception as step_exc:
                    _log_step(dw_conn, run_id, step_name, t0, None, "FAILED", str(step_exc))
                    raise
    except Exception as exc:
        print(f"ETL failed (run_id={run_id}): {exc}", file=sys.stderr)
        return 1

    print(f"ETL completed successfully (run_id={run_id}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
