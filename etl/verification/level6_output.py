"""Level 6: run the real ETL (T1 -> T2 -> T2 replay) in the verification sandbox and compare with expected rows."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from decimal import Decimal

from etl.db import connect_mssql, split_sql_batches
from .core import ROOT, Report

FIX = ROOT / "tests" / "fixtures"
DEFAULTS = {"SOURCE_HOST": "localhost", "SOURCE_PORT": "14341", "SOURCE_DB": "LibSys", "DW_HOST": "localhost", "DW_PORT": "14342", "DW_DB": "LibraryDW"}
COUNT_TABLES = ("BOOK", "LIBRARY_BRANCH", "LIBRARY_USER", "DEBT_STATUS", "TIME", "BOOK_BORROWING", "DEBT", "FLAT_BOOK_BORROWING")
DIMS = "JOIN dbo.BOOK b ON f.Id_Book = b.Id_Book JOIN dbo.LIBRARY_BRANCH br ON f.Id_Branch = br.Id_Branch JOIN dbo.LIBRARY_USER u ON f.Id_User = u.Id_User"
FACT_KEYS = "f.BorrowID, b.BookID, br.BranchName, u.UserCardNumber, u.ValidFrom AS UserValidFrom"
QUERIES = {  # names match the keys of tests/fixtures/expected/after_t*.json
    "books": "SELECT BookID, ISBN, Title, Genre, PublishingYear, AuthorFirstName, AuthorLastName, AuthorFullName FROM dbo.BOOK",
    "branches": "SELECT BranchName, District, Address, PostalCode, SizeCategory, OpeningHoursCategory FROM dbo.LIBRARY_BRANCH",
    "users": "SELECT UserCardNumber, RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus, ValidFrom, ValidTo, "
    "CAST(IsCurrent AS BIT) AS IsCurrent FROM dbo.LIBRARY_USER",
    "borrowings": f"SELECT {FACT_KEYS}, f.Id_BorrowDate, f.Id_DueDate, f.Id_ReturnDate, f.LoanDurationDays, f.OverdueDays "
    f"FROM dbo.BOOK_BORROWING f {DIMS}",
    "debts": f"SELECT {FACT_KEYS}, f.Id_DueDate, f.Id_DebtStartDate, f.Id_ReturnDate, f.Id_NotificationDate, f.Id_SettlementDate, "
    "f.Id_NotificationTime, f.Id_SettlementTime, ds.DebtStatus, f.OverdueDays, f.SettledFineEUR, f.FineAmountEUR, "
    f"f.OutstandingFineEUR, f.ResolutionDays FROM dbo.DEBT f {DIMS} JOIN dbo.DEBT_STATUS ds ON f.Id_DebtStatus = ds.Id_DebtStatus",
    "totals": "SELECT COALESCE((SELECT SUM(OutstandingFineEUR) FROM dbo.DEBT), 0) AS total_outstanding_fine_eur, "
    "COALESCE((SELECT SUM(FineAmountEUR) FROM dbo.DEBT), 0) AS total_fine_amount_eur, "
    "COALESCE((SELECT SUM(IsWeekend) FROM dbo.FLAT_BOOK_BORROWING), 0) AS flat_weekend_count",
}
SURROGATE_KEYS = "SELECT u.Id_User, u.UserCardNumber, u.ValidFrom, f.BorrowID FROM dbo.LIBRARY_USER u LEFT JOIN dbo.BOOK_BORROWING f ON f.Id_User = u.Id_User"


def _env() -> dict[str, str]:
    """Resolves verification DB settings from VERIFY_* env vars, falling back to local verify ports or active container hosts."""
    if not os.environ.get("VERIFY_SOURCE_HOST") and os.environ.get("SOURCE_HOST"):
        return {
            "SOURCE_HOST": os.environ["SOURCE_HOST"], "SOURCE_PORT": os.environ.get("SOURCE_PORT", "1433"), "SOURCE_DB": "LibSys_Verify",
            "DW_HOST": os.environ.get("DW_HOST", os.environ["SOURCE_HOST"]), "DW_PORT": os.environ.get("DW_PORT", "1433"), "DW_DB": "LibraryDW_Verify",
        }
    return {k: os.environ.get(f"VERIFY_{k}", v) for k, v in DEFAULTS.items()}


def _connect(side: str, database: str | None = None):
    """Opens a SQL Server connection to either the verification source or DW instance."""
    e, pwd = _env(), os.environ.get("MSSQL_SA_PASSWORD", "")
    if not pwd:
        raise RuntimeError("MSSQL_SA_PASSWORD must be set for Level 6.")
    return connect_mssql(e[f"{side}_HOST"], int(e[f"{side}_PORT"]), database or e[f"{side}_DB"], os.environ.get("MSSQL_USER", "sa"), pwd)


def connect_verify_dw():
    """Returns a live connection to the verification data warehouse database."""
    return _connect("DW")


def _run_sql(conn, path) -> None:
    """Executes a multi-batch DDL/seed SQL file, targeting the configured verification DB names."""
    e = _env()
    text = re.sub(r"\bLibraryDW\b", e["DW_DB"], re.sub(r"\bLibSys\b", e["SOURCE_DB"], path.read_text(encoding="utf-8")))
    cur = conn.cursor()
    for batch in split_sql_batches(text):
        cur.execute(batch)
        while cur.nextset():
            pass


def _rows(conn, sql: str) -> list[dict]:
    """Runs a SELECT query and returns normalized row dictionaries for deterministic comparison."""
    cur = conn.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    norm = lambda v: round(float(v), 2) if isinstance(v, Decimal) else v.strftime("%Y-%m-%d") if isinstance(v, date) else v
    return [{c: norm(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


def _same(a, b) -> bool:
    """Compares two query results (order-independent multiset check for row lists)."""
    bag = lambda rows: Counter(json.dumps(r, sort_keys=True, default=str) for r in rows)
    return bag(a) == bag(b) if isinstance(a, list) else a == b


def verify_batch_state(conn, second_batch: bool, report: Report) -> dict:
    """Compares every warehouse table and total against the hand-derived Batch 1 or Batch 2 fixture."""
    n = 2 if second_batch else 1
    expected = json.loads((FIX / "expected" / f"after_t{n}.json").read_text(encoding="utf-8"))
    got = {name: _rows(conn, sql) for name, sql in QUERIES.items()}
    got["totals"] = got["totals"][0]
    got["counts"] = {t: _rows(conn, f"SELECT COUNT(*) AS n FROM dbo.{t}")[0]["n"] for t in COUNT_TABLES}
    for name in (*QUERIES, "counts"):
        if _same(got[name], expected[name]):
            report.ok(f"Batch {n}: {name} match the expected result")
        else:
            report.fail(f"Batch {n}: {name} differ from the expected result — got {got[name]}")
    got["keys"] = _rows(conn, SURROGATE_KEYS)
    return got


def _etl(*args: str) -> None:
    """Invokes the real etl/run_etl.py pipeline against the verification sandbox databases."""
    env = {**os.environ, **{k: v for k, v in _env().items()}, "PYTHONPATH": str(ROOT)}
    res = subprocess.run([sys.executable, str(ROOT / "etl" / "run_etl.py"), *args], cwd=ROOT, env=env, capture_output=True, text=True)
    if res.returncode:
        raise RuntimeError(f"ETL {args} failed:\n{res.stdout}\n{res.stderr}")


def run(report: Report) -> None:
    """Resets the sandbox DBs and verifies Batch 1, Batch 2 (SCD1/SCD2), and Batch 2 replay idempotency."""
    t1 = ("--xlsx", str(FIX / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31")
    t2 = ("--xlsx", str(FIX / "HQ_Library_T2.xlsx"), "--scd-date", "2026-01-01", "--etl-date", "2026-11-30")
    try:
        with _connect("SOURCE", "master") as c:
            _run_sql(c, ROOT / "scripts" / "create_schema.sql")
        with _connect("SOURCE") as c:
            _run_sql(c, FIX / "libsys_t1.sql")
        with _connect("DW", "master") as c:
            db = _env()["DW_DB"]
            c.cursor().execute(f"IF DB_ID('{db}') IS NOT NULL BEGIN ALTER DATABASE [{db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{db}]; END")
            for ddl in ("01_create_dw_schema.sql", "03_flat_tables_and_views.sql", "04_partitioning_and_indexes.sql"):
                _run_sql(c, ROOT / "dw_sql" / ddl)

        _etl(*t1)
        with connect_verify_dw() as c:
            first = verify_batch_state(c, False, report)
        with _connect("SOURCE") as c:
            _run_sql(c, FIX / "libsys_t2.sql")
        _etl(*t2)
        with connect_verify_dw() as c:
            second = verify_batch_state(c, True, report)
        user_keys = lambda s: {(r["Id_User"], r["UserCardNumber"], r["ValidFrom"]) for r in s["keys"]}
        if user_keys(first) <= user_keys(second):
            report.ok("SCD2 history: every Batch 1 LIBRARY_USER version kept its surrogate key after Batch 2.")
        else:
            report.fail(f"SCD2 history lost after Batch 2: {user_keys(first) - user_keys(second)}")

        _etl(*t2)
        with connect_verify_dw() as c:
            replay = verify_batch_state(c, True, report)
        if all(_same(replay[k], second[k]) for k in second):
            report.ok("Idempotency: re-running Batch 2 left every table unchanged.")
        else:
            report.fail("Idempotency: re-running Batch 2 changed warehouse rows.")
    except Exception as exc:  # Docker/SQL/ETL problem -> one clear FAIL
        report.fail(f"Level 6 sandbox error: {exc}")
