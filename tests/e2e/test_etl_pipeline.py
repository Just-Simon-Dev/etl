"""End-to-end tests for initial T1 load, incremental T2 load, SCD2, idempotency, Cube API, verify.py, and rejects."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import requests

from tests.conftest import (
    FIXTURES,
    ROOT,
    apply_libsys_t2,
    connect_dw,
    connect_source,
    fetch_dicts,
    load_expected,
    reset_dw_schema,
    reset_libsys_t1,
    run_script,
)


def _snapshot_dw() -> dict[str, Any]:
    with connect_dw() as conn:
        counts = {}
        for tbl in (
            "BOOK",
            "LIBRARY_BRANCH",
            "LIBRARY_USER",
            "DEBT_STATUS",
            "TIME",
            "BOOK_BORROWING",
            "DEBT",
            "FLAT_BOOK_BORROWING",
        ):
            counts[tbl] = fetch_dicts(conn, f"SELECT COUNT(*) AS cnt FROM dbo.{tbl}")[0]["cnt"]

        books = fetch_dicts(
            conn,
            "SELECT BookID, ISBN, Title, Genre, PublishingYear, AuthorFirstName, AuthorLastName, AuthorFullName "
            "FROM dbo.BOOK ORDER BY BookID",
        )
        branches = fetch_dicts(
            conn,
            "SELECT BranchName, District, Address, PostalCode, SizeCategory, OpeningHoursCategory "
            "FROM dbo.LIBRARY_BRANCH ORDER BY BranchName",
        )
        users = fetch_dicts(
            conn,
            "SELECT UserCardNumber, RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus, "
            "ValidFrom, ValidTo, CAST(IsCurrent AS BIT) AS IsCurrent "
            "FROM dbo.LIBRARY_USER ORDER BY UserCardNumber, ValidFrom",
        )
        for u in users:
            u["IsCurrent"] = bool(u["IsCurrent"])

        borrowings = fetch_dicts(
            conn,
            """
            SELECT
                bb.BorrowID,
                b.BookID,
                br.BranchName,
                u.UserCardNumber,
                u.ValidFrom AS UserValidFrom,
                bb.Id_BorrowDate,
                bb.Id_DueDate,
                bb.Id_ReturnDate,
                bb.LoanDurationDays,
                bb.OverdueDays
            FROM dbo.BOOK_BORROWING bb
            JOIN dbo.BOOK b ON bb.Id_Book = b.Id_Book
            JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch
            JOIN dbo.LIBRARY_USER u ON bb.Id_User = u.Id_User
            ORDER BY bb.BorrowID
            """,
        )
        debts = fetch_dicts(
            conn,
            """
            SELECT
                d.BorrowID,
                b.BookID,
                br.BranchName,
                u.UserCardNumber,
                u.ValidFrom AS UserValidFrom,
                d.Id_DueDate,
                d.Id_DebtStartDate,
                d.Id_ReturnDate,
                d.Id_NotificationDate,
                d.Id_SettlementDate,
                d.Id_NotificationTime,
                d.Id_SettlementTime,
                ds.DebtStatus,
                d.OverdueDays,
                d.SettledFineEUR,
                d.FineAmountEUR,
                d.OutstandingFineEUR,
                d.ResolutionDays
            FROM dbo.DEBT d
            JOIN dbo.BOOK b ON d.Id_Book = b.Id_Book
            JOIN dbo.LIBRARY_BRANCH br ON d.Id_Branch = br.Id_Branch
            JOIN dbo.LIBRARY_USER u ON d.Id_User = u.Id_User
            JOIN dbo.DEBT_STATUS ds ON d.Id_DebtStatus = ds.Id_DebtStatus
            ORDER BY d.BorrowID
            """,
        )
        totals_row = fetch_dicts(
            conn,
            """
            SELECT
                COALESCE((SELECT SUM(OutstandingFineEUR) FROM dbo.DEBT), 0) AS total_outstanding_fine_eur,
                COALESCE((SELECT SUM(FineAmountEUR) FROM dbo.DEBT), 0) AS total_fine_amount_eur,
                COALESCE((SELECT SUM(IsWeekend) FROM dbo.FLAT_BOOK_BORROWING), 0) AS flat_weekend_count
            """,
        )[0]

    return {
        "counts": counts,
        "books": books,
        "branches": branches,
        "users": users,
        "borrowings": borrowings,
        "debts": debts,
        "totals": totals_row,
    }


class _PipelineState:
    t1: dict[str, Any] | None = None
    t2: dict[str, Any] | None = None
    t2_rerun: dict[str, Any] | None = None

    @classmethod
    def ensure_t1(cls) -> dict[str, Any]:
        assert (ROOT / "etl" / "run_etl.py").exists(), "Missing implementation file: etl/run_etl.py"
        if cls.t1 is None:
            reset_libsys_t1()
            reset_dw_schema()
            res = run_script(
                "etl/run_etl.py",
                ["--xlsx", str(FIXTURES / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31"],
            )
            assert res.returncode == 0, f"T1 ETL failed:\n{res.stdout}\n{res.stderr}"
            cls.t1 = _snapshot_dw()
        return cls.t1

    @classmethod
    def ensure_t2(cls) -> dict[str, Any]:
        cls.ensure_t1()
        if cls.t2 is None:
            apply_libsys_t2()
            res = run_script(
                "etl/run_etl.py",
                [
                    "--xlsx",
                    str(FIXTURES / "HQ_Library_T2.xlsx"),
                    "--scd-date",
                    "2026-01-01",
                    "--etl-date",
                    "2026-11-30",
                ],
            )
            assert res.returncode == 0, f"T2 ETL failed:\n{res.stdout}\n{res.stderr}"
            cls.t2 = _snapshot_dw()
        return cls.t2

    @classmethod
    def ensure_t2_rerun(cls) -> dict[str, Any]:
        cls.ensure_t2()
        if cls.t2_rerun is None:
            res = run_script(
                "etl/run_etl.py",
                [
                    "--xlsx",
                    str(FIXTURES / "HQ_Library_T2.xlsx"),
                    "--scd-date",
                    "2026-01-01",
                    "--etl-date",
                    "2026-11-30",
                ],
            )
            assert res.returncode == 0, f"T2 rerun ETL failed:\n{res.stdout}\n{res.stderr}"
            cls.t2_rerun = _snapshot_dw()
        return cls.t2_rerun


def _assert_matches_expected(actual: dict[str, Any], expected: dict[str, Any]) -> None:
    assert actual["counts"] == expected["counts"]
    assert actual["books"] == expected["books"]
    assert actual["branches"] == expected["branches"]
    assert actual["users"] == expected["users"]
    assert actual["borrowings"] == expected["borrowings"]
    assert actual["debts"] == expected["debts"]
    assert actual["totals"] == expected["totals"]


def test_initial_load_t1() -> None:
    actual = _PipelineState.ensure_t1()
    expected = load_expected("after_t1.json")
    _assert_matches_expected(actual, expected)


def test_incremental_load_t2() -> None:
    actual = _PipelineState.ensure_t2()
    expected = load_expected("after_t2.json")
    _assert_matches_expected(actual, expected)


def test_point_in_time_scd2_join() -> None:
    actual = _PipelineState.ensure_t2()
    by_borrow = {b["BorrowID"]: b for b in actual["borrowings"]}
    assert by_borrow[102]["UserCardNumber"] == "CARD0000002"
    assert by_borrow[102]["UserValidFrom"] == "2023-05-15"
    assert by_borrow[105]["UserCardNumber"] == "CARD0000002"
    assert by_borrow[105]["UserValidFrom"] == "2026-01-01"

    with connect_dw() as conn:
        rows = fetch_dicts(
            conn,
            "SELECT BorrowID, EducationLevel, EmploymentStatus FROM dbo.FLAT_BOOK_BORROWING WHERE BorrowID IN (102, 105) ORDER BY BorrowID",
        )
    assert rows == [
        {"BorrowID": 102, "EducationLevel": "Secondary", "EmploymentStatus": "Student"},
        {"BorrowID": 105, "EducationLevel": "Higher", "EmploymentStatus": "Employed"},
    ]


def test_idempotent_rerun() -> None:
    before = _PipelineState.ensure_t2()
    after = _PipelineState.ensure_t2_rerun()
    assert after == before


def test_referential_integrity_and_scd2_invariants() -> None:
    _PipelineState.ensure_t2_rerun()
    with connect_dw() as conn:
        untrusted = fetch_dicts(
            conn,
            "SELECT name, is_disabled, is_not_trusted FROM sys.foreign_keys WHERE is_disabled = 1 OR is_not_trusted = 1",
        )
        assert untrusted == [], f"Disabled or untrusted foreign keys found: {untrusted}"

        bad_current = fetch_dicts(
            conn,
            """
            SELECT UserCardNumber, SUM(CAST(IsCurrent AS INT)) AS current_cnt
            FROM dbo.LIBRARY_USER
            GROUP BY UserCardNumber
            HAVING SUM(CAST(IsCurrent AS INT)) <> 1
            """,
        )
        assert bad_current == [], f"Users without exactly one IsCurrent=1 row: {bad_current}"

        overlaps = fetch_dicts(
            conn,
            """
            SELECT a.UserCardNumber, a.Id_User AS id1, b.Id_User AS id2
            FROM dbo.LIBRARY_USER a
            JOIN dbo.LIBRARY_USER b
              ON a.UserCardNumber = b.UserCardNumber
             AND a.Id_User < b.Id_User
             AND a.ValidFrom < b.ValidTo
             AND b.ValidFrom < a.ValidTo
            """,
        )
        assert overlaps == [], f"Overlapping SCD2 validity intervals found: {overlaps}"


def test_flat_table_matches_semantic_view() -> None:
    _PipelineState.ensure_t2_rerun()
    with connect_dw() as conn:
        tbl_rows = fetch_dicts(conn, "SELECT * FROM dbo.FLAT_BOOK_BORROWING ORDER BY BorrowID")
        view_rows = fetch_dicts(conn, "SELECT * FROM dbo.FLAT_BOOK_BORROWING_VIEW ORDER BY BorrowID")
    assert len(tbl_rows) == 7
    assert tbl_rows == view_rows


def test_cube_semantic_layer_smoke() -> None:
    _PipelineState.ensure_t2_rerun()
    cube_url = os.environ.get("CUBE_URL", "http://localhost:4001").rstrip("/")

    def _cube_load(query: dict[str, Any]) -> list[dict[str, Any]]:
        last_err = ""
        for _ in range(20):
            resp = requests.get(f"{cube_url}/cubejs-api/v1/load", params={"query": json.dumps(query)}, timeout=10)
            data = resp.json()
            if resp.status_code == 200 and "data" in data:
                return data["data"]
            last_err = f"{resp.status_code}: {data}"
            time.sleep(1)
        raise AssertionError(f"Cube API did not return data from {cube_url}: {last_err}")

    borrowing_data = _cube_load({"measures": ["book_borrowing.count"]})
    assert int(float(borrowing_data[0]["book_borrowing.count"])) == 7

    debt_data = _cube_load(
        {
            "measures": ["debt.total_outstanding_debt"],
            "filters": [{"member": "debt_status.debt_status", "operator": "equals", "values": ["Unpaid"]}],
        }
    )
    assert round(float(debt_data[0]["debt.total_outstanding_debt"]), 2) == 7.80

    flat_tenure = _cube_load(
        {
            "measures": ["flat_book_borrowing.count"],
            "dimensions": ["flat_book_borrowing.user_tenure_group"],
        }
    )
    total_flat = sum(int(float(r["flat_book_borrowing.count"])) for r in flat_tenure)
    assert total_flat == 7


def test_verify_script_pass_and_corrupt_detection(tmp_path: Path) -> None:
    assert (ROOT / "etl" / "verify.py").exists(), "Missing implementation file: etl/verify.py"
    _PipelineState.ensure_t2_rerun()

    ok_out = tmp_path / "verify_ok.json"
    r_ok = run_script(
        "etl/verify.py",
        ["--xlsx", str(FIXTURES / "HQ_Library_T2.xlsx"), "--etl-date", "2026-11-30", "--output", str(ok_out)],
    )
    assert r_ok.returncode == 0, f"verify.py failed on valid DW:\n{r_ok.stdout}\n{r_ok.stderr}"
    assert json.loads(ok_out.read_text(encoding="utf-8"))["passed"] is True

    bad_out = tmp_path / "verify_bad.json"
    with connect_dw() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE dbo.LIBRARY_USER SET IsCurrent = 1 WHERE UserCardNumber = 'CARD0000002'")
        try:
            r_bad = run_script(
                "etl/verify.py",
                ["--xlsx", str(FIXTURES / "HQ_Library_T2.xlsx"), "--etl-date", "2026-11-30", "--output", str(bad_out)],
            )
            assert r_bad.returncode != 0, "verify.py should fail when two SCD2 rows have IsCurrent=1"
            assert json.loads(bad_out.read_text(encoding="utf-8"))["passed"] is False
        finally:
            cur.execute(
                "UPDATE dbo.LIBRARY_USER SET IsCurrent = 0 "
                "WHERE UserCardNumber = 'CARD0000002' AND CAST(ValidFrom AS DATE) = '2023-05-15'"
            )


def test_rejects_abort_on_invalid_source_row() -> None:
    _PipelineState.ensure_t2_rerun()
    with connect_source("LibSys") as src_conn:
        cur = src_conn.cursor()
        cur.execute("DELETE FROM dbo.Borrowing WHERE IDBorrow = 999")
        cur.execute(
            """
            INSERT INTO dbo.Borrowing
                (IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate, ExpectedReturnDate, ActualReturnDate, FKLibrarianID)
            VALUES
                (999, 'CARD0000001', 1, 1, '2026-10-20', '2026-11-19', '2026-10-10', 'LIB001')
            """
        )
        try:
            res = run_script(
                "etl/run_etl.py",
                [
                    "--xlsx",
                    str(FIXTURES / "HQ_Library_T2.xlsx"),
                    "--scd-date",
                    "2026-01-01",
                    "--etl-date",
                    "2026-11-30",
                    "--max-rejects",
                    "0",
                ],
            )
            assert res.returncode != 0, "run_etl.py should fail when invalid source row exceeds --max-rejects 0"
            with connect_dw() as dw_conn:
                rejects = fetch_dicts(dw_conn, "SELECT * FROM dbo.etl_reject")
                assert len(rejects) >= 1
                assert any("999" in str(v) for row in rejects for v in row.values())
                bad_fact = fetch_dicts(dw_conn, "SELECT BorrowID FROM dbo.BOOK_BORROWING WHERE BorrowID = 999")
                assert bad_fact == []
        finally:
            cur.execute("DELETE FROM dbo.Borrowing WHERE IDBorrow = 999")
            with connect_dw() as dw_conn:
                dw_conn.cursor().execute("IF OBJECT_ID('dbo.etl_reject', 'U') IS NOT NULL DELETE FROM dbo.etl_reject")
