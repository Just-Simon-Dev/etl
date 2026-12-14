"""Unit tests for Task 5 Part II static ETL verification guardrails (Levels 1-5)."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

from tests.conftest import ROOT

FLAT_COLUMNS = (
    "BorrowID, BookID, UserCardNumber, Id_Branch, "
    "ISBN, Title, Genre, PublishingYear, AuthorFullName, "
    "BranchName, District, SizeCategory, OpeningHoursCategory, "
    "RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus, "
    "BorrowDate, BorrowYear, BorrowQuarter, BorrowMonthNo, BorrowMonth, BorrowDayOfWeek, BorrowWorkingDay, "
    "DueDate, ReturnDate, DebtStartDate, NotificationDate, SettlementDate, DebtStatus, "
    "LoanDurationDays, OverdueDays, FineAmountEUR, OutstandingFineEUR, ResolutionDays, "
    "AgeAtBorrowing, BorrowingAgeGroupCode, BorrowingAgeGroup, "
    "MembershipTenureDays, UserTenureGroupCode, UserTenureGroup, IsWeekend"
)


def _make_clean_sql_dir(tmp_path: Path, name: str = "clean_sql") -> Path:
    """Create a normalized, rule-compliant copy of etl/sql/ for single-bug mutation tests."""
    dst = tmp_path / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ROOT / "etl" / "sql", dst)

    for path in dst.glob("*.sql"):
        txt = path.read_text(encoding="utf-8")
        txt = txt.replace("'{{ETL_DATE}}'", "CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'ETL_DATE'))")
        txt = txt.replace("'{{SCD_DATE}}'", "CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'SCD_DATE'))")
        txt = txt.replace("'{{RUN_ID}}'", "CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'RUN_ID'))")
        txt = txt.replace("'{{MAX_REJECTS}}'", "CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'MAX_REJECTS'))")
        path.write_text(txt, encoding="utf-8")

    # 03: remove dynamic sequence restart inside dimension script if present
    p03 = dst / "03_dim_debt_status.sql"
    t03 = re.sub(
        r"DECLARE\s+@max_ds\s+INT.*?END;\s*",
        "",
        p03.read_text(encoding="utf-8"),
        flags=re.DOTALL,
    )
    p03.write_text(t03, encoding="utf-8")

    # 06: ensure standard T-SQL EXCEPT comparison, NOT EXISTS on version insert, and no attribute UPDATE on LIBRARY_USER
    p06 = dst / "06_dim_user_scd2.sql"
    t06 = p06.read_text(encoding="utf-8")
    t06 = re.sub(
        r"WHERE\s+cur\.YearOfBirth\s+IS\s+DISTINCT\s+FROM\s+s\.YearOfBirth.*?s\.EmploymentStatus;",
        (
            "WHERE EXISTS (\n"
            "        SELECT cur.YearOfBirth, cur.Gender, cur.EducationLevel, cur.EmploymentStatus\n"
            "        EXCEPT\n"
            "        SELECT s.YearOfBirth, s.Gender, s.EducationLevel, s.EmploymentStatus\n"
            "    );"
        ),
        t06,
        flags=re.DOTALL,
    )
    if "u.ValidFrom = @ScdDate" not in t06:
        t06 = t06.replace(
            "FROM #ChangedUsers ch\n    WHERE @ScdDate > ch.OldValidFrom;",
            (
                "FROM #ChangedUsers ch\n"
                "    WHERE @ScdDate > ch.OldValidFrom\n"
                "      AND NOT EXISTS (\n"
                "          SELECT 1 FROM dbo.LIBRARY_USER u\n"
                "          WHERE u.UserCardNumber = ch.UserCardNumber AND u.ValidFrom = @ScdDate\n"
                "      );"
            ),
        )
    t06 = re.sub(
        r"--\s*2b\..*?WHERE\s+@ScdDate\s*<=\s*ch\.OldValidFrom;",
        (
            "IF EXISTS (SELECT 1 FROM #ChangedUsers ch WHERE @ScdDate <= ch.OldValidFrom)\n"
            "        THROW 50206, 'SCD2 effective date must be strictly after current ValidFrom.', 1;"
        ),
        t06,
        flags=re.DOTALL,
    )
    p06.write_text(t06, encoding="utf-8")

    # 09: replace permanent-table SELECT INTO / ALTER / wildcard SELECT * with explicit column lists
    p09 = dst / "09_flat_and_partitioned.sql"
    p09.write_text(
        f"""-- 09: Rebuild FLAT_BOOK_BORROWING from FLAT_BOOK_BORROWING_VIEW and sync partitioned tables
SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_VIEW', 'V') IS NULL
        THROW 50205, 'Missing dbo.FLAT_BOOK_BORROWING_VIEW.', 1;

    TRUNCATE TABLE dbo.FLAT_BOOK_BORROWING;
    INSERT INTO dbo.FLAT_BOOK_BORROWING ({FLAT_COLUMNS})
    SELECT {FLAT_COLUMNS}
    FROM dbo.FLAT_BOOK_BORROWING_VIEW;

    IF OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL
    BEGIN
        TRUNCATE TABLE dbo.BOOK_BORROWING_PARTITIONED;
        INSERT INTO dbo.BOOK_BORROWING_PARTITIONED (
            BorrowID, Id_Book, Id_Branch, Id_User, Id_BorrowDate, Id_DueDate, Id_ReturnDate, LoanDurationDays, OverdueDays
        )
        SELECT
            BorrowID, Id_Book, Id_Branch, Id_User, Id_BorrowDate, Id_DueDate, Id_ReturnDate, LoanDurationDays, OverdueDays
        FROM dbo.BOOK_BORROWING;
    END;

    IF OBJECT_ID('dbo.DEBT_PARTITIONED', 'U') IS NOT NULL
    BEGIN
        TRUNCATE TABLE dbo.DEBT_PARTITIONED;
        INSERT INTO dbo.DEBT_PARTITIONED (
            BorrowID, Id_User, Id_Branch, Id_Book,
            Id_DueDate, Id_DebtStartDate, Id_ReturnDate, Id_NotificationDate, Id_SettlementDate,
            Id_NotificationTime, Id_SettlementTime, Id_DebtStatus,
            OverdueDays, SettledFineEUR, FineAmountEUR, OutstandingFineEUR, ResolutionDays
        )
        SELECT
            BorrowID, Id_User, Id_Branch, Id_Book,
            Id_DueDate, Id_DebtStartDate, Id_ReturnDate, Id_NotificationDate, Id_SettlementDate,
            Id_NotificationTime, Id_SettlementTime, Id_DebtStatus,
            OverdueDays, SettledFineEUR, FineAmountEUR, OutstandingFineEUR, ResolutionDays
        FROM dbo.DEBT;
    END;

    IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL
    BEGIN
        TRUNCATE TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED;
        INSERT INTO dbo.FLAT_BOOK_BORROWING_PARTITIONED ({FLAT_COLUMNS})
        SELECT {FLAT_COLUMNS}
        FROM dbo.FLAT_BOOK_BORROWING;
    END;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
""",
        encoding="utf-8",
    )
    return dst


def _load_verifier():
    assert (ROOT / "etl" / "verification" / "__init__.py").exists(), "Missing etl/verification/__init__.py"
    from etl.verification import run_verification

    return run_verification


def test_clean_reference_sql_passes_levels_1_to_5(tmp_path: Path) -> None:
    run_verification = _load_verifier()
    clean_dir = _make_clean_sql_dir(tmp_path)

    report = run_verification(
        checks=("syntax", "schema", "security", "data-quality", "business"),
        etl_dir=clean_dir,
        partitioned=True,
    )
    assert report.errors == 0, f"Expected 0 FAILs on clean SQL, got {report.errors}: {report.fails}"
    assert report.reviews >= 1, "Runtime QUOTENAME/sequence EXEC in 00 and 10 must be flagged as REVIEW"


def test_level1_catches_syntax_error_and_reviews_runtime_exec(tmp_path: Path) -> None:
    run_verification = _load_verifier()
    bad_dir = _make_clean_sql_dir(tmp_path, "bad_l1")

    p04 = bad_dir / "04_dim_book.sql"
    p04.write_text(
        p04.read_text(encoding="utf-8").replace("AuthorFirstName, AuthorLastName, AuthorFullName\n    )", "AuthorFirstName, AuthorLastName, AuthorFullName\n"),
        encoding="utf-8",
    )

    report = run_verification(checks=("syntax",), etl_dir=bad_dir)
    assert report.errors >= 1
    assert any("04_dim_book.sql" in msg for msg in report.fails)
    assert report.reviews >= 1


def test_level2_catches_unknown_table_column_and_arity(tmp_path: Path) -> None:
    run_verification = _load_verifier()

    # 1. Unknown column typo in INSERT column list
    d_col = _make_clean_sql_dir(tmp_path, "bad_l2_col")
    p05 = d_col / "05_dim_branch.sql"
    p05.write_text(p05.read_text(encoding="utf-8").replace("SizeCategory, OpeningHoursCategory", "SizeCategry, OpeningHoursCategory"), encoding="utf-8")
    r_col = run_verification(checks=("schema",), etl_dir=d_col, partitioned=True)
    assert r_col.errors >= 1
    assert any("sizecategry" in msg.lower() for msg in r_col.fails)

    # 2. Unknown table reference
    d_tbl = _make_clean_sql_dir(tmp_path, "bad_l2_tbl")
    p03 = d_tbl / "03_dim_debt_status.sql"
    p03.write_text(p03.read_text(encoding="utf-8").replace("FROM src.DebtRecord", "FROM dbo.GHOST_TABLE"), encoding="utf-8")
    r_tbl = run_verification(checks=("schema",), etl_dir=d_tbl, partitioned=True)
    assert r_tbl.errors >= 1
    assert any("ghost_table" in msg.lower() for msg in r_tbl.fails)

    # 3. INSERT vs SELECT column count (arity) mismatch
    d_arity = _make_clean_sql_dir(tmp_path, "bad_l2_arity")
    p04 = d_arity / "04_dim_book.sql"
    p04.write_text(p04.read_text(encoding="utf-8").replace("        s.AuthorFullName\n    FROM BookSource", "    FROM BookSource"), encoding="utf-8")
    r_arity = run_verification(checks=("schema",), etl_dir=d_arity, partitioned=True)
    assert r_arity.errors >= 1


def test_level3_catches_forbidden_dml_ddl_wrong_target_and_injection(tmp_path: Path) -> None:
    run_verification = _load_verifier()

    # 1. Forbidden DELETE instead of TRUNCATE
    d_del = _make_clean_sql_dir(tmp_path, "bad_l3_del")
    p09 = d_del / "09_flat_and_partitioned.sql"
    p09.write_text(p09.read_text(encoding="utf-8").replace("TRUNCATE TABLE dbo.FLAT_BOOK_BORROWING;", "DELETE FROM dbo.FLAT_BOOK_BORROWING;"), encoding="utf-8")
    r_del = run_verification(checks=("security",), etl_dir=d_del)
    assert r_del.errors >= 1
    assert any("delete" in msg.lower() for msg in r_del.fails)

    # 2. Forbidden DROP of permanent fact table
    d_drop = _make_clean_sql_dir(tmp_path, "bad_l3_drop")
    (d_drop / "07_fact_borrowing.sql").write_text(
        "DROP TABLE dbo.BOOK_BORROWING;\n" + (d_drop / "07_fact_borrowing.sql").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    r_drop = run_verification(checks=("security",), etl_dir=d_drop)
    assert r_drop.errors >= 1
    assert any("drop" in msg.lower() for msg in r_drop.fails)

    # 3. Wrong target table write (04_dim_book.sql writing into dbo.DEBT_STATUS)
    d_tgt = _make_clean_sql_dir(tmp_path, "bad_l3_tgt")
    (d_tgt / "04_dim_book.sql").write_text(
        (d_tgt / "04_dim_book.sql").read_text(encoding="utf-8")
        + "\nINSERT INTO dbo.DEBT_STATUS (Id_DebtStatus, DebtStatus) VALUES (99, 'Unpaid');\n",
        encoding="utf-8",
    )
    r_tgt = run_verification(checks=("security",), etl_dir=d_tgt)
    assert r_tgt.errors >= 1

    # 4. Raw text-pasted template placeholder / password injection
    d_inj = _make_clean_sql_dir(tmp_path, "bad_l3_inj")
    p01 = d_inj / "01_dim_date.sql"
    p01.write_text(
        p01.read_text(encoding="utf-8").replace("CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'ETL_DATE'))", "'{{ETL_DATE}}'"),
        encoding="utf-8",
    )
    r_inj = run_verification(checks=("security",), etl_dir=d_inj)
    assert r_inj.errors >= 1
    assert any("injection" in msg.lower() or "etl_date" in msg.lower() for msg in r_inj.fails)


def test_level4_catches_missing_duplicate_guard_and_scd2_overwrite(tmp_path: Path) -> None:
    run_verification = _load_verifier()

    # 1. Missing WHERE NOT EXISTS duplicate filter on BOOK_BORROWING insert
    d_dup = _make_clean_sql_dir(tmp_path, "bad_l4_dup")
    p07 = d_dup / "07_fact_borrowing.sql"
    p07.write_text(
        re.sub(
            r"WHERE\s+NOT\s+EXISTS\s*\(\s*SELECT\s+1\s+FROM\s+dbo\.BOOK_BORROWING.*?\);",
            ";",
            p07.read_text(encoding="utf-8"),
            flags=re.DOTALL,
        ),
        encoding="utf-8",
    )
    r_dup = run_verification(checks=("data-quality",), etl_dir=d_dup)
    assert r_dup.errors >= 1
    assert any("book_borrowing" in msg.lower() for msg in r_dup.fails)

    # 2. Illegal SCD2 attribute overwrite on dbo.LIBRARY_USER
    d_scd = _make_clean_sql_dir(tmp_path, "bad_l4_scd")
    p06 = d_scd / "06_dim_user_scd2.sql"
    p06.write_text(
        p06.read_text(encoding="utf-8")
        + "\nUPDATE dbo.LIBRARY_USER SET EducationLevel = 'Master' WHERE IsCurrent = 1;\n",
        encoding="utf-8",
    )
    r_scd = run_verification(checks=("data-quality",), etl_dir=d_scd)
    assert r_scd.errors >= 1
    assert any("library_user" in msg.lower() for msg in r_scd.fails)


def test_level5_catches_broken_business_rule(tmp_path: Path) -> None:
    run_verification = _load_verifier()

    # 1. Altered branch size threshold (150 -> 160)
    d_br = _make_clean_sql_dir(tmp_path, "bad_l5_branch")
    p05 = d_br / "05_dim_branch.sql"
    p05.write_text(p05.read_text(encoding="utf-8").replace("UsableArea < 150", "UsableArea < 160"), encoding="utf-8")
    r_br = run_verification(checks=("business",), etl_dir=d_br)
    assert r_br.errors >= 1

    # 2. Altered unpaid daily fine rate (0.30 -> 0.50)
    d_fine = _make_clean_sql_dir(tmp_path, "bad_l5_fine")
    p08 = d_fine / "08_fact_debt.sql"
    p08.write_text(p08.read_text(encoding="utf-8").replace("0.30", "0.50"), encoding="utf-8")
    r_fine = run_verification(checks=("business",), etl_dir=d_fine)
    assert r_fine.errors >= 1


def test_cli_entry_point_and_exit_codes(tmp_path: Path) -> None:
    assert (ROOT / "etl" / "verification" / "__main__.py").exists(), "Missing etl/verification/__main__.py"
    clean_dir = _make_clean_sql_dir(tmp_path, "cli_clean")

    res_ok = subprocess.run(
        [sys.executable, "-m", "etl.verification", "static", "--partitioned", "--etl-dir", str(clean_dir)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_ok.returncode in (0, 2), f"Expected exit code 0 or 2 on clean SQL:\n{res_ok.stdout}\n{res_ok.stderr}"
    assert "Summary: FAIL=0" in res_ok.stdout

    bad_dir = _make_clean_sql_dir(tmp_path, "cli_bad")
    p09 = bad_dir / "09_flat_and_partitioned.sql"
    p09.write_text(p09.read_text(encoding="utf-8").replace("TRUNCATE TABLE dbo.FLAT_BOOK_BORROWING;", "DELETE FROM dbo.FLAT_BOOK_BORROWING;"), encoding="utf-8")
    res_bad = subprocess.run(
        [sys.executable, "-m", "etl.verification", "security", "--etl-dir", str(bad_dir)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_bad.returncode == 1
    assert "[FAIL]" in res_bad.stdout
