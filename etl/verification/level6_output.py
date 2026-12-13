"""Level 6: Sandbox output correctness across Batch 1 -> Batch 2 -> Batch 2 replay."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pyodbc

from etl.db import connect_mssql, split_sql_batches
from .core import ROOT, Report

FIXTURES = ROOT / "tests" / "fixtures"


def _creds() -> tuple[str, str]:
    pwd = os.environ.get("MSSQL_SA_PASSWORD", "").strip()
    if not pwd:
        raise RuntimeError("MSSQL_SA_PASSWORD must be set to run Level 6 sandbox verification.")
    return os.environ.get("MSSQL_USER", "sa"), pwd


def _can_connect(host: str, port: int, user: str, pwd: str) -> bool:
    try:
        with connect_mssql(host, port, "master", user, pwd):
            return True
    except Exception:
        return False


def _resolve_endpoints() -> tuple[str, int, str, str, int, str]:
    user, pwd = _creds()
    if os.environ.get("VERIFY_SOURCE_HOST"):
        return (
            os.environ["VERIFY_SOURCE_HOST"],
            int(os.environ.get("VERIFY_SOURCE_PORT", "1433")),
            os.environ.get("VERIFY_SOURCE_DB", "LibSys"),
            os.environ.get("VERIFY_DW_HOST", "verify-dw-db"),
            int(os.environ.get("VERIFY_DW_PORT", "1433")),
            os.environ.get("VERIFY_DW_DB", "LibraryDW"),
        )
    if _can_connect("localhost", 14341, user, pwd) and _can_connect("localhost", 14342, user, pwd):
        return ("localhost", 14341, "LibSys", "localhost", 14342, "LibraryDW")
    if shutil.which("docker") and (ROOT / "docker-compose.verify.yml").exists():
        res = subprocess.run(
            ["docker", "compose", "-f", str(ROOT / "docker-compose.verify.yml"), "up", "-d", "--wait", "verify-source-db", "verify-dw-db"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and _can_connect("localhost", 14341, user, pwd):
            return ("localhost", 14341, "LibSys", "localhost", 14342, "LibraryDW")
    # Fallback when executing inside an isolated test runner container without host Docker socket
    shost = os.environ.get("SOURCE_HOST", "localhost")
    sport = int(os.environ.get("SOURCE_PORT", "14331"))
    dhost = os.environ.get("DW_HOST", "localhost")
    dport = int(os.environ.get("DW_PORT", "14332"))
    return (shost, sport, "LibSys_Verify", dhost, dport, "LibraryDW_Verify")


def connect_verify_dw() -> pyodbc.Connection:
    user, pwd = _creds()
    _, _, _, dhost, dport, ddb = _resolve_endpoints()
    return connect_mssql(dhost, dport, ddb, user, pwd)


def _exec_batches(conn: pyodbc.Connection, sql_text: str) -> None:
    cur = conn.cursor()
    for batch in split_sql_batches(sql_text):
        cur.execute(batch)
        while cur.nextset():
            pass


def _norm(val: Any) -> Any:
    if isinstance(val, Decimal):
        return round(float(val), 2)
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, date):
        return val.isoformat()
    return val


def _rows(conn: pyodbc.Connection, query: str) -> list[dict[str, Any]]:
    cur = conn.cursor()
    cur.execute(query)
    cols = [d[0] for d in cur.description]
    return [{c: _norm(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


def _compare(report: Report, label: str, actual: Any, expected: Any) -> None:
    if isinstance(actual, list) and isinstance(expected, list):
        ca = Counter(json.dumps(x, sort_keys=True) for x in actual)
        ce = Counter(json.dumps(x, sort_keys=True) for x in expected)
        if ca == ce:
            report.ok(label)
        else:
            miss = [json.loads(k) for k in list((ce - ca).elements())[:2]]
            extra = [json.loads(k) for k in list((ca - ce).elements())[:2]]
            report.fail(f"{label} — missing={miss}, extra={extra}")
    elif actual == expected:
        report.ok(label)
    else:
        report.fail(f"{label} — actual={actual} != expected={expected}")


def verify_batch_state(dw_conn: pyodbc.Connection, second_batch: bool, report: Report) -> dict[str, Any]:
    exp = json.loads((FIXTURES / "expected" / ("after_t2.json" if second_batch else "after_t1.json")).read_text(encoding="utf-8"))
    tag = "Batch 2" if second_batch else "Batch 1"

    counts = {
        tbl: _rows(dw_conn, f"SELECT COUNT(*) AS cnt FROM dbo.{tbl}")[0]["cnt"]
        for tbl in ("BOOK", "LIBRARY_BRANCH", "LIBRARY_USER", "DEBT_STATUS", "TIME", "BOOK_BORROWING", "DEBT", "FLAT_BOOK_BORROWING")
    }
    _compare(report, f"{tag}: exact row counts across all 8 warehouse tables", counts, exp["counts"])

    books = _rows(dw_conn, "SELECT BookID, ISBN, Title, Genre, PublishingYear, AuthorFirstName, AuthorLastName, AuthorFullName FROM dbo.BOOK")
    _compare(report, f"{tag}: BOOK dimension attributes and primary authors", books, exp["books"])

    branches = _rows(dw_conn, "SELECT BranchName, District, Address, PostalCode, SizeCategory, OpeningHoursCategory FROM dbo.LIBRARY_BRANCH")
    _compare(report, f"{tag}: LIBRARY_BRANCH SCD1 categories and thresholds", branches, exp["branches"])

    users = _rows(
        dw_conn,
        "SELECT UserCardNumber, RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus, "
        "ValidFrom, ValidTo, CAST(IsCurrent AS BIT) AS IsCurrent FROM dbo.LIBRARY_USER",
    )
    for u in users:
        u["IsCurrent"] = bool(u["IsCurrent"])
    _compare(report, f"{tag}: LIBRARY_USER SCD2 versions, validity intervals, and IsCurrent flags", users, exp["users"])

    borrowings = _rows(
        dw_conn,
        "SELECT bb.BorrowID, b.BookID, br.BranchName, u.UserCardNumber, u.ValidFrom AS UserValidFrom, "
        "bb.Id_BorrowDate, bb.Id_DueDate, bb.Id_ReturnDate, bb.LoanDurationDays, bb.OverdueDays "
        "FROM dbo.BOOK_BORROWING bb JOIN dbo.BOOK b ON bb.Id_Book = b.Id_Book "
        "JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch JOIN dbo.LIBRARY_USER u ON bb.Id_User = u.Id_User",
    )
    _compare(report, f"{tag}: BOOK_BORROWING facts & point-in-time SCD2 user bindings", borrowings, exp["borrowings"])

    debts = _rows(
        dw_conn,
        "SELECT d.BorrowID, b.BookID, br.BranchName, u.UserCardNumber, u.ValidFrom AS UserValidFrom, "
        "d.Id_DueDate, d.Id_DebtStartDate, d.Id_ReturnDate, d.Id_NotificationDate, d.Id_SettlementDate, "
        "d.Id_NotificationTime, d.Id_SettlementTime, ds.DebtStatus, d.OverdueDays, d.SettledFineEUR, "
        "d.FineAmountEUR, d.OutstandingFineEUR, d.ResolutionDays "
        "FROM dbo.DEBT d JOIN dbo.BOOK b ON d.Id_Book = b.Id_Book JOIN dbo.LIBRARY_BRANCH br ON d.Id_Branch = br.Id_Branch "
        "JOIN dbo.LIBRARY_USER u ON d.Id_User = u.Id_User JOIN dbo.DEBT_STATUS ds ON d.Id_DebtStatus = ds.Id_DebtStatus",
    )
    _compare(report, f"{tag}: DEBT accumulating snapshot milestones and 0.30 EUR/day fines", debts, exp["debts"])

    totals = _rows(
        dw_conn,
        "SELECT COALESCE((SELECT SUM(OutstandingFineEUR) FROM dbo.DEBT), 0) AS total_outstanding_fine_eur, "
        "COALESCE((SELECT SUM(FineAmountEUR) FROM dbo.DEBT), 0) AS total_fine_amount_eur, "
        "COALESCE((SELECT SUM(IsWeekend) FROM dbo.FLAT_BOOK_BORROWING), 0) AS flat_weekend_count",
    )[0]
    _compare(report, f"{tag}: aggregate EUR debt totals and FLAT_BOOK_BORROWING weekend count", totals, exp["totals"])

    leftover = _rows(dw_conn, "SELECT name FROM sys.objects WHERE schema_id = SCHEMA_ID('dbo') AND name LIKE 'temp[_]%'")
    _compare(report, f"{tag}: zero leftover temporary working tables", leftover, [])

    user_keys = {
        (r["Id_User"], r["UserCardNumber"], r["ValidFrom"])
        for r in _rows(dw_conn, "SELECT Id_User, UserCardNumber, ValidFrom FROM dbo.LIBRARY_USER")
    }
    raw_snapshot = {
        t: _rows(dw_conn, f"SELECT * FROM dbo.{t} ORDER BY 1")
        for t in ("BOOK", "LIBRARY_BRANCH", "LIBRARY_USER", "BOOK_BORROWING", "DEBT", "FLAT_BOOK_BORROWING")
    }
    return {"user_keys": user_keys, "tables": raw_snapshot}


def _run_etl_cli(args: list[str], endpoints: tuple[str, int, str, str, int, str]) -> None:
    shost, sport, sdb, dhost, dport, ddb = endpoints
    env = os.environ.copy()
    env.update(
        {
            "SOURCE_HOST": shost,
            "SOURCE_PORT": str(sport),
            "SOURCE_DB": sdb,
            "DW_HOST": dhost,
            "DW_PORT": str(dport),
            "DW_DB": ddb,
            "PYTHONPATH": str(ROOT),
        }
    )
    res = subprocess.run([sys.executable, str(ROOT / "etl" / "run_etl.py"), *args], cwd=str(ROOT), env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ETL run failed ({args}):\n{res.stdout}\n{res.stderr}")


def run(report: Report) -> None:
    try:
        user, pwd = _creds()
        endpoints = _resolve_endpoints()
        shost, sport, sdb, dhost, dport, ddb = endpoints

        with connect_mssql(shost, sport, "master", user, pwd) as smaster:
            src_ddl = re.sub(r"\bLibSys\b", sdb, (ROOT / "scripts" / "create_schema.sql").read_text(encoding="utf-8"))
            _exec_batches(smaster, src_ddl)
        with connect_mssql(shost, sport, sdb, user, pwd) as sconn:
            _exec_batches(sconn, re.sub(r"\bLibSys\b", sdb, (FIXTURES / "libsys_t1.sql").read_text(encoding="utf-8")))

        with connect_mssql(dhost, dport, "master", user, pwd) as dmaster:
            _exec_batches(
                dmaster,
                f"IF DB_ID('{ddb}') IS NOT NULL BEGIN ALTER DATABASE [{ddb}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{ddb}]; END",
            )
            for ddl in ("01_create_dw_schema.sql", "03_flat_tables_and_views.sql", "04_partitioning_and_indexes.sql"):
                _exec_batches(dmaster, re.sub(r"\bLibraryDW\b", ddb, (ROOT / "dw_sql" / ddl).read_text(encoding="utf-8")))

        _run_etl_cli(["--xlsx", str(FIXTURES / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31"], endpoints)
        with connect_mssql(dhost, dport, ddb, user, pwd) as dw_conn:
            first = verify_batch_state(dw_conn, second_batch=False, report=report)

        with connect_mssql(shost, sport, sdb, user, pwd) as sconn:
            _exec_batches(sconn, re.sub(r"\bLibSys\b", sdb, (FIXTURES / "libsys_t2.sql").read_text(encoding="utf-8")))

        t2_args = ["--xlsx", str(FIXTURES / "HQ_Library_T2.xlsx"), "--scd-date", "2026-01-01", "--etl-date", "2026-11-30"]
        _run_etl_cli(t2_args, endpoints)
        with connect_mssql(dhost, dport, ddb, user, pwd) as dw_conn:
            second = verify_batch_state(dw_conn, second_batch=True, report=report)

        if first["user_keys"] <= second["user_keys"]:
            report.ok("SCD2 history preservation: all Batch 1 LIBRARY_USER surrogate keys and ValidFrom timestamps survived Batch 2.")
        else:
            report.fail(f"SCD2 history lost keys between Batch 1 and Batch 2: {first['user_keys'] - second['user_keys']}")

        _run_etl_cli(t2_args, endpoints)
        with connect_mssql(dhost, dport, ddb, user, pwd) as dw_conn:
            replay = verify_batch_state(dw_conn, second_batch=True, report=report)

        if replay["tables"] == second["tables"]:
            report.ok("Idempotency: re-running Batch 2 with identical inputs left all warehouse tables unchanged.")
        else:
            report.fail("Idempotency violation: re-running Batch 2 changed warehouse rows.")
    except Exception as exc:
        report.fail(f"Level 6 sandbox error: {exc}")
