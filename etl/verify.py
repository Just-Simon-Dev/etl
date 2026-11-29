#!/usr/bin/env python3
"""Reconciliation and data-quality verification for LibraryDW against LibSys + HQ_Library xlsx."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.db import connect_dw, connect_source, load_db_settings  # noqa: E402
from etl.transforms import clean_branches_df, clean_demographics_df  # noqa: E402


def _scalar(conn, sql: str, params: tuple[Any, ...] = ()) -> Any:
    cur = conn.cursor()
    cur.execute(sql, params)
    row = cur.fetchone()
    return row[0] if row else None


def run_verification(xlsx_path: Path, etl_date_str: str) -> dict[str, Any]:
    settings = load_db_settings()
    checks: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, actual: Any, expected: Any, detail: str = "") -> None:
        checks.append(
            {
                "name": name,
                "passed": bool(passed),
                "actual": actual,
                "expected": expected,
                "detail": detail,
            }
        )

    branches_df = clean_branches_df(pd.read_excel(xlsx_path, sheet_name="Branches_Info"))
    demo_df = clean_demographics_df(pd.read_excel(xlsx_path, sheet_name="User_Demographics"))

    with connect_source(settings) as src_conn, connect_dw(settings) as dw_conn:
        # 1. Row count reconciliation: BOOK, LIBRARY_BRANCH, distinct LIBRARY_USER, BOOK_BORROWING, DEBT
        src_books = int(_scalar(src_conn, "SELECT COUNT(*) FROM dbo.Book"))
        dw_books = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.BOOK"))
        add_check("book_count", dw_books == src_books, dw_books, src_books)

        src_branches = int(_scalar(src_conn, "SELECT COUNT(*) FROM dbo.LibraryBranch"))
        dw_branches = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.LIBRARY_BRANCH"))
        add_check("branch_count", dw_branches == src_branches and dw_branches == len(branches_df), dw_branches, src_branches)

        src_users = int(_scalar(src_conn, "SELECT COUNT(*) FROM dbo.UserAccount"))
        dw_distinct_users = int(_scalar(dw_conn, "SELECT COUNT(DISTINCT UserCardNumber) FROM dbo.LIBRARY_USER"))
        add_check("distinct_user_count", dw_distinct_users == src_users and dw_distinct_users >= len(demo_df), dw_distinct_users, src_users)

        src_borrows = int(_scalar(src_conn, "SELECT COUNT(*) FROM dbo.Borrowing"))
        dw_borrows = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.BOOK_BORROWING"))
        add_check("borrowing_fact_count", dw_borrows == src_borrows, dw_borrows, src_borrows)

        src_debts = int(_scalar(src_conn, "SELECT COUNT(*) FROM dbo.DebtRecord"))
        dw_debts = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.DEBT"))
        add_check("debt_fact_count", dw_debts == src_debts, dw_debts, src_debts)

        # 2. Foreign-key trust & zero untrusted/disabled constraints
        untrusted_fks = int(
            _scalar(
                dw_conn,
                "SELECT COUNT(*) FROM sys.foreign_keys WHERE is_disabled = 1 OR is_not_trusted = 1",
            )
        )
        add_check("all_foreign_keys_trusted", untrusted_fks == 0, untrusted_fks, 0)

        # 3. SCD2 invariants on LIBRARY_USER
        bad_current = int(
            _scalar(
                dw_conn,
                """
                SELECT COUNT(*) FROM (
                    SELECT UserCardNumber
                    FROM dbo.LIBRARY_USER
                    GROUP BY UserCardNumber
                    HAVING SUM(CAST(IsCurrent AS INT)) <> 1
                ) x
                """,
            )
        )
        add_check("scd2_single_current_per_card", bad_current == 0, bad_current, 0)

        overlapping_scd2 = int(
            _scalar(
                dw_conn,
                """
                SELECT COUNT(*)
                FROM dbo.LIBRARY_USER a
                JOIN dbo.LIBRARY_USER b
                  ON a.UserCardNumber = b.UserCardNumber
                 AND a.Id_User < b.Id_User
                 AND a.ValidFrom < b.ValidTo
                 AND b.ValidFrom < a.ValidTo
                """,
            )
        )
        add_check("scd2_non_overlapping_intervals", overlapping_scd2 == 0, overlapping_scd2, 0)

        # 4. Special dimension members present
        special_dates = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.DATE WHERE Id_Date IN (-1, -2, -3)"))
        add_check("special_date_members", special_dates == 3, special_dates, 3)

        special_time = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.TIME WHERE Id_Time = -1"))
        add_check("special_time_member", special_time == 1, special_time, 1)

        # 5. Flat table matches semantic view
        flat_cnt = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.FLAT_BOOK_BORROWING"))
        view_cnt = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.FLAT_BOOK_BORROWING_VIEW"))
        add_check("flat_table_row_count", flat_cnt == view_cnt and flat_cnt == dw_borrows, flat_cnt, view_cnt)

        # 6. Partitioned tables match base tables (if created)
        has_part = int(_scalar(dw_conn, "SELECT CASE WHEN OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED', 'U') IS NULL THEN 0 ELSE 1 END"))
        if has_part:
            bb_part = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.BOOK_BORROWING_PARTITIONED"))
            debt_part = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.DEBT_PARTITIONED"))
            flat_part = int(_scalar(dw_conn, "SELECT COUNT(*) FROM dbo.FLAT_BOOK_BORROWING_PARTITIONED"))
            add_check("partitioned_borrowing_parity", bb_part == dw_borrows, bb_part, dw_borrows)
            add_check("partitioned_debt_parity", debt_part == dw_debts, debt_part, dw_debts)
            add_check("partitioned_flat_parity", flat_part == flat_cnt, flat_part, flat_cnt)

        # 7. Measure reconciliation: settled fine sum in DW vs source
        src_settled = round(
            float(_scalar(src_conn, "SELECT COALESCE(SUM(FineAmount), 0) FROM dbo.DebtRecord WHERE DebtStatus = 'Settled'")),
            2,
        )
        dw_settled = round(
            float(
                _scalar(
                    dw_conn,
                    """
                    SELECT COALESCE(SUM(d.SettledFineEUR), 0)
                    FROM dbo.DEBT d
                    JOIN dbo.DEBT_STATUS ds ON d.Id_DebtStatus = ds.Id_DebtStatus
                    WHERE ds.DebtStatus = 'Settled'
                    """,
                )
            ),
            2,
        )
        add_check("settled_fine_sum_reconciliation", dw_settled == src_settled, dw_settled, src_settled)

    overall_passed = all(c["passed"] for c in checks)
    return {
        "passed": overall_passed,
        "etl_date": etl_date_str,
        "xlsx": str(xlsx_path),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--xlsx", type=Path, required=True, help="Path to HQ_Library_T1/T2.xlsx")
    p.add_argument("--etl-date", default=date.today().isoformat(), help="ETL reference date YYYY-MM-DD")
    p.add_argument("--output", type=Path, required=True, help="Output JSON path for verification report")
    args = p.parse_args(argv)

    try:
        report = run_verification(args.xlsx, args.etl_date)
    except Exception as exc:
        err_report = {"passed": False, "error": str(exc)}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(err_report, indent=2), encoding="utf-8")
        print(f"Verification error: {exc}", file=sys.stderr)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    failed = [c["name"] for c in report["checks"] if not c["passed"]]
    if failed:
        print(f"Verification FAILED on checks: {failed}. Report written to: {args.output}", file=sys.stderr)
        return 1

    print(f"Success! All {len(report['checks'])} verification checks passed. Data written to: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
