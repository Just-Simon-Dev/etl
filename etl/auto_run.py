#!/usr/bin/env python3
"""Automated end-to-end bootstrap executed once SQL Server and Cube containers are healthy.

Runs the complete lifecycle automatically:
  1. Generates HQ_Library_T1.xlsx & HQ_Library_T2.xlsx if missing (e.g. fresh git clone) and seeds LibSys (T1).
  2. Executes Initial ETL Load (T1 -> LibraryDW, initializing DW schema, views, and partitions).
  3. Applies T2 operational delta in LibSys and executes Incremental ETL Load (T2 -> LibraryDW).
  4. Runs obligatory 15-check reconciliation (etl/verify.py -> reports/verify_latest.json).
  5. Runs partitioned vs. non-partitioned benchmark (experiments/bench_partitioning.py -> reports/).
  6. Verifies live Cube Semantic Layer REST API readiness.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.db import DbSettings, connect_source, execute_sql_script, load_db_settings  # noqa: E402
from etl.run_etl import main as run_etl_main  # noqa: E402
from etl.transforms import clean_branches_df, clean_demographics_df  # noqa: E402
from etl.verify import main as verify_main  # noqa: E402
from experiments.bench_partitioning import main as bench_main  # noqa: E402

DATA_DIR = ROOT / "data"
REPORTS_DIR = ROOT / "reports"

NAMES = ["Anna", "Jan", "Piotr", "Maria", "Katarzyna", "Tomasz", "Michal", "Ewa"]
SURNAMES = ["Nowak", "Kowalski", "Wisniewski", "Wojcik", "Kaminski", "Zielinski"]
GENRES = ["Fiction", "Biography", "Science", "Crime", "Fantasy", "History"]
DISTRICTS = ["Centrum", "Wrzeszcz", "Oliwa", "Przymorze", "Morena"]
EDU = ["Primary", "Secondary", "Higher", "Student"]
EMP = ["Employed", "Unemployed", "Student", "Retired"]


def _banner(step: str) -> None:
    print(f"\n{'=' * 72}\n==> {step}\n{'=' * 72}", flush=True)


def _ensure_excel_snapshots(t1_path: Path, t2_path: Path, n_users_t1: int = 10_000, n_users_t2: int = 12_000) -> None:
    if t1_path.exists() and t2_path.exists():
        print(f"Found existing Excel snapshots: {t1_path.name}, {t2_path.name}", flush=True)
        return

    print(f"Generating Excel snapshots in {DATA_DIR} (T1={n_users_t1:,} users, T2={n_users_t2:,} users)...", flush=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    branches_t1 = pd.DataFrame(
        [
            {
                "BranchID": i,
                "BranchName": f"Branch {i}",
                "Address": f"Street {i}",
                "PostalCode": f"80-{i:03d}",
                "UsableArea": 120 if i % 5 == 0 else 200,
                "WeeklyOpeningHours": 25 if i % 4 == 0 else 40,
            }
            for i in range(1, 21)
        ]
    )
    demo_t1 = pd.DataFrame(
        [
            {
                "UserCardNumber": f"CARD{i:07d}",
                "YearOfBirth": rng.randint(1955, 2009),
                "Gender": rng.choice(["F", "M"]),
                "EducationLevel": rng.choice(EDU),
                "EmploymentStatus": rng.choice(EMP),
            }
            for i in range(1, n_users_t1 + 1)
        ]
    )
    with pd.ExcelWriter(t1_path) as writer:
        branches_t1.to_excel(writer, sheet_name="Branches_Info", index=False)
        demo_t1.to_excel(writer, sheet_name="User_Demographics", index=False)

    branches_t2 = branches_t1.copy()
    branches_t2.loc[:4, "UsableArea"] = 300  # SCD1 Medium -> Large transition

    demo_t1_mutated = demo_t1.copy()
    demo_t1_mutated.loc[:100, "EducationLevel"] = "Higher"  # SCD2 transitions

    demo_t2_new = pd.DataFrame(
        [
            {
                "UserCardNumber": f"CARD{i:07d}",
                "YearOfBirth": rng.randint(1955, 2009),
                "Gender": rng.choice(["F", "M"]),
                "EducationLevel": rng.choice(EDU),
                "EmploymentStatus": rng.choice(EMP),
            }
            for i in range(n_users_t1 + 1, n_users_t2 + 1)
        ]
    )
    demo_t2 = pd.concat([demo_t1_mutated, demo_t2_new], ignore_index=True)
    with pd.ExcelWriter(t2_path) as writer:
        branches_t2.to_excel(writer, sheet_name="Branches_Info", index=False)
        demo_t2.to_excel(writer, sheet_name="User_Demographics", index=False)


def _seed_libsys_t1(settings: DbSettings, t1_xlsx: Path, n_borrows_t1: int) -> tuple[int, int]:
    branches_df = clean_branches_df(pd.read_excel(t1_xlsx, sheet_name="Branches_Info"))
    demo_t1_df = clean_demographics_df(pd.read_excel(t1_xlsx, sheet_name="User_Demographics"))

    with connect_source(settings, database="master") as master_conn:
        execute_sql_script(master_conn, ROOT / "scripts" / "create_schema.sql")

    rng = random.Random(42)
    n_branches = len(branches_df)
    n_users_t1 = len(demo_t1_df)

    with connect_source(settings) as conn:
        cur = conn.cursor()
        cur.fast_executemany = True

        cur.executemany(
            "INSERT INTO dbo.Author (IDAuthor, FirstName, LastName) VALUES (?, ?, ?)",
            [(i, rng.choice(NAMES), rng.choice(SURNAMES)) for i in range(1, 501)],
        )
        cur.executemany(
            "INSERT INTO dbo.Book (IDBook, ISBN, Title, Genre, PublishingYear) VALUES (?, ?, ?, ?, ?)",
            [(i, f"978-83-{i:06d}", f"Book {i}", GENRES[i % len(GENRES)], 1985 + (i % 40)) for i in range(1, 2001)],
        )
        cur.executemany(
            "INSERT INTO dbo.BookAuthor (FKBook, FKAuthor) VALUES (?, ?)",
            [(i, (i % 500) + 1) for i in range(1, 2001)],
        )
        cur.executemany(
            "INSERT INTO dbo.LibraryBranch (IDBranch, BranchName, District) VALUES (?, ?, ?)",
            [
                (int(r["BranchID"]), str(r["BranchName"]), DISTRICTS[int(r["BranchID"]) % len(DISTRICTS)])
                for r in branches_df.to_dict(orient="records")
            ],
        )
        cur.executemany(
            "INSERT INTO dbo.UserAccount (UserCardNumber, FirstName, LastName, RegistrationDate, UserStatus) VALUES (?, ?, ?, ?, ?)",
            [
                (str(r["UserCardNumber"]), rng.choice(NAMES), rng.choice(SURNAMES), date(2022, 6, 1), "Active")
                for r in demo_t1_df.to_dict(orient="records")
            ],
        )

        # Set-based generation of T1 borrowings across 2023, 2024, and 2025
        cur.execute(
            f"""
            ;WITH N AS (
                SELECT TOP ({n_borrows_t1}) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) AS rn
                FROM sys.all_objects a CROSS JOIN sys.all_objects b
            ),
            Gen AS (
                SELECT
                    CAST(rn AS INT) AS IDBorrow,
                    'CARD' + RIGHT('0000000' + CAST(((rn * 37) % {n_users_t1}) + 1 AS VARCHAR(10)), 7) AS FKUserCard,
                    CAST(((rn * 13) % 2000) + 1 AS INT) AS FKBook,
                    CAST(((rn * 7) % {n_branches}) + 1 AS INT) AS FKBranch,
                    DATEADD(DAY, (rn * 19) % 330, DATEFROMPARTS(2023 + ((rn - 1) % 3), 1, 1)) AS BorrowDate,
                    rn
                FROM N
            )
            INSERT INTO dbo.Borrowing
                (IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate, ExpectedReturnDate, ActualReturnDate, FKLibrarianID)
            SELECT
                IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate,
                DATEADD(DAY, 30, BorrowDate),
                CASE
                    WHEN rn % 20 = 0 AND rn % 80 = 0 THEN NULL
                    WHEN rn % 20 = 0 THEN DATEADD(DAY, 31 + (rn % 20), BorrowDate)
                    ELSE DATEADD(DAY, 5 + (rn % 22), BorrowDate)
                END,
                'LIB001'
            FROM Gen;

            INSERT INTO dbo.DebtRecord
                (IDDebt, FKBorrow, FineAmount, DebtStatus, NotificationSendDate, SettlementDate)
            SELECT
                IDBorrow,
                IDBorrow,
                CASE
                    WHEN ActualReturnDate IS NOT NULL
                        THEN CAST(DATEDIFF(DAY, ExpectedReturnDate, ActualReturnDate) * 0.30 AS DECIMAL(10,2))
                    ELSE NULL
                END,
                CASE WHEN ActualReturnDate IS NOT NULL THEN 'Settled' ELSE 'Unpaid' END,
                DATEADD(HOUR, 9, CAST(DATEADD(DAY, 1, ExpectedReturnDate) AS DATETIME)),
                CASE WHEN ActualReturnDate IS NOT NULL THEN DATEADD(HOUR, 14, CAST(ActualReturnDate AS DATETIME)) ELSE NULL END
            FROM dbo.Borrowing
            WHERE IDBorrow % 20 = 0;

            UPDATE dbo.UserAccount
            SET UserStatus = 'Debtor'
            WHERE UserCardNumber IN (
                SELECT b.FKUserCard
                FROM dbo.Borrowing b
                JOIN dbo.DebtRecord d ON b.IDBorrow = d.FKBorrow
                WHERE d.DebtStatus = 'Unpaid'
            );
            """
        )
    return n_branches, n_users_t1


def _apply_libsys_t2_delta(
    settings: DbSettings,
    t1_xlsx: Path,
    t2_xlsx: Path,
    n_branches: int,
    n_borrows_t1: int,
    n_borrows_t2: int,
) -> None:
    t1_cards = set(clean_demographics_df(pd.read_excel(t1_xlsx, sheet_name="User_Demographics"))["UserCardNumber"])
    demo_t2_df = clean_demographics_df(pd.read_excel(t2_xlsx, sheet_name="User_Demographics"))
    new_users = [r for r in demo_t2_df.to_dict(orient="records") if r["UserCardNumber"] not in t1_cards]
    n_users_total = len(demo_t2_df)

    rng = random.Random(99)
    with connect_source(settings) as conn:
        cur = conn.cursor()
        cur.fast_executemany = True

        if new_users:
            cur.executemany(
                "INSERT INTO dbo.UserAccount (UserCardNumber, FirstName, LastName, RegistrationDate, UserStatus) VALUES (?, ?, ?, ?, ?)",
                [
                    (str(r["UserCardNumber"]), rng.choice(NAMES), rng.choice(SURNAMES), date(2026, 1, 1), "Active")
                    for r in new_users
                ],
            )

        # Return & settle half of previously open T1 overdue borrowings, and insert new 2026 T2 borrowings
        cur.execute(
            f"""
            UPDATE b
            SET b.ActualReturnDate = DATEADD(DAY, 42, b.BorrowDate)
            FROM dbo.Borrowing b
            WHERE b.ActualReturnDate IS NULL AND b.IDBorrow % 160 = 0;

            UPDATE d
            SET
                d.DebtStatus = 'Settled',
                d.FineAmount = CAST(DATEDIFF(DAY, b.ExpectedReturnDate, b.ActualReturnDate) * 0.30 AS DECIMAL(10,2)),
                d.SettlementDate = DATEADD(HOUR, 15, CAST(DATEADD(DAY, 1, b.ActualReturnDate) AS DATETIME))
            FROM dbo.DebtRecord d
            JOIN dbo.Borrowing b ON b.IDBorrow = d.FKBorrow
            WHERE d.DebtStatus = 'Unpaid' AND b.ActualReturnDate IS NOT NULL;

            ;WITH N AS (
                SELECT TOP ({n_borrows_t2}) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) AS rn
                FROM sys.all_objects a CROSS JOIN sys.all_objects b
            ),
            Gen AS (
                SELECT
                    CAST({n_borrows_t1} + rn AS INT) AS IDBorrow,
                    'CARD' + RIGHT('0000000' + CAST(((rn * 41) % {n_users_total}) + 1 AS VARCHAR(10)), 7) AS FKUserCard,
                    CAST(((rn * 17) % 2000) + 1 AS INT) AS FKBook,
                    CAST(((rn * 11) % {n_branches}) + 1 AS INT) AS FKBranch,
                    DATEADD(DAY, (rn * 23) % 330, CAST('2026-01-02' AS DATE)) AS BorrowDate,
                    rn
                FROM N
            )
            INSERT INTO dbo.Borrowing
                (IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate, ExpectedReturnDate, ActualReturnDate, FKLibrarianID)
            SELECT
                IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate,
                DATEADD(DAY, 30, BorrowDate),
                CASE
                    WHEN rn % 20 = 0 AND rn % 100 = 0 THEN NULL
                    WHEN rn % 20 = 0 THEN DATEADD(DAY, 31 + (rn % 18), BorrowDate)
                    ELSE DATEADD(DAY, 4 + (rn % 20), BorrowDate)
                END,
                'LIB002'
            FROM Gen;

            INSERT INTO dbo.DebtRecord
                (IDDebt, FKBorrow, FineAmount, DebtStatus, NotificationSendDate, SettlementDate)
            SELECT
                IDBorrow,
                IDBorrow,
                CASE
                    WHEN ActualReturnDate IS NOT NULL
                        THEN CAST(DATEDIFF(DAY, ExpectedReturnDate, ActualReturnDate) * 0.30 AS DECIMAL(10,2))
                    ELSE NULL
                END,
                CASE
                    WHEN ActualReturnDate IS NULL THEN 'Unpaid'
                    WHEN IDBorrow % 200 = 0 THEN 'Waived'
                    ELSE 'Settled'
                END,
                DATEADD(HOUR, 10, CAST(DATEADD(DAY, 1, ExpectedReturnDate) AS DATETIME)),
                CASE WHEN ActualReturnDate IS NOT NULL THEN DATEADD(HOUR, 16, CAST(ActualReturnDate AS DATETIME)) ELSE NULL END
            FROM dbo.Borrowing
            WHERE IDBorrow > {n_borrows_t1} AND (IDBorrow - {n_borrows_t1}) % 20 = 0;

            UPDATE dbo.DebtRecord SET FineAmount = 0.00 WHERE DebtStatus = 'Waived';
            """
        )


def _verify_cube_ready(cube_url: str, expected_borrows: int) -> None:
    url = f"{cube_url.rstrip('/')}/cubejs-api/v1/load"
    query = json.dumps({"measures": ["book_borrowing.count"]})
    last_err = ""
    for _ in range(25):
        try:
            resp = requests.get(url, params={"query": query}, timeout=10)
            payload = resp.json()
            if resp.status_code == 200 and "data" in payload:
                actual = int(float(payload["data"][0]["book_borrowing.count"]))
                if actual != expected_borrows:
                    raise RuntimeError(f"Cube count mismatch: got {actual}, expected {expected_borrows}")
                print(f"[OK] Cube Semantic Layer verified ({actual:,} borrowings served via {cube_url}).", flush=True)
                return
            last_err = f"{resp.status_code}: {payload}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(1)
    raise RuntimeError(f"Cube API verification failed at {url}: {last_err}")


def main() -> int:
    t0 = time.perf_counter()
    settings = load_db_settings()
    n_t1 = int(os.environ.get("BOOTSTRAP_BORROWS_T1", "60000"))
    n_t2 = int(os.environ.get("BOOTSTRAP_BORROWS_T2", "40000"))
    cube_url = os.environ.get("CUBE_URL", "").strip()

    t1_xlsx = DATA_DIR / "HQ_Library_T1.xlsx"
    t2_xlsx = DATA_DIR / "HQ_Library_T2.xlsx"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    _banner(f"[1/6] Preparing Operational Sources (T1 = {n_t1:,} borrowings)")
    _ensure_excel_snapshots(t1_xlsx, t2_xlsx)
    n_branches, _ = _seed_libsys_t1(settings, t1_xlsx, n_t1)

    _banner("[2/6] Running Initial ETL Load (Snapshot T1 -> LibraryDW)")
    rc = run_etl_main(["--clean-dw", "--xlsx", str(t1_xlsx), "--etl-date", "2025-12-31"])
    if rc != 0:
        return rc

    _banner(f"[3/6] Applying T2 Delta (+{n_t2:,} borrowings, SCD1/SCD2) & Incremental ETL Load")
    _apply_libsys_t2_delta(settings, t1_xlsx, t2_xlsx, n_branches, n_t1, n_t2)
    rc = run_etl_main(["--xlsx", str(t2_xlsx), "--scd-date", "2026-01-01", "--etl-date", "2026-12-31"])
    if rc != 0:
        return rc

    _banner("[4/6] Running Obligatory Source-vs-DW Verification (15 checks)")
    rc = verify_main(
        [
            "--xlsx",
            str(t2_xlsx),
            "--etl-date",
            "2026-12-31",
            "--output",
            str(REPORTS_DIR / "verify_latest.json"),
        ]
    )
    if rc != 0:
        return rc

    _banner("[5/6] Running Partitioned vs. Non-Partitioned Performance Benchmark")
    rc = bench_main(
        [
            "--warmup",
            "1",
            "--repeats",
            "5",
            "--output-json",
            str(REPORTS_DIR / "partitioning_benchmark.json"),
            "--output-md",
            str(REPORTS_DIR / "partitioning_benchmark.md"),
        ]
    )
    if rc != 0:
        return rc

    if cube_url:
        _banner("[6/6] Verifying Live Cube Semantic Layer API")
        _verify_cube_ready(cube_url, expected_borrows=n_t1 + n_t2)

    elapsed = time.perf_counter() - t0
    print(
        f"\n{'=' * 72}\n"
        f"AUTOMATED PIPELINE COMPLETE in {elapsed:.1f}s!\n"
        f"  - LibraryDW loaded: {n_t1 + n_t2:,} borrowings (T1 + T2 incremental)\n"
        f"  - Verification report: reports/verify_latest.json\n"
        f"  - Benchmark report:    reports/partitioning_benchmark.md\n"
        f"  - Cube Playground UI:  http://localhost:4000\n"
        f"{'=' * 72}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
