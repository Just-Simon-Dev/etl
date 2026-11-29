"""Unit tests for individual T-SQL dimension generation scripts (DATE, TIME, DEBT_STATUS)."""
from __future__ import annotations

from tests.conftest import FIXTURES, ROOT, connect_dw, fetch_dicts, reset_dw_schema, reset_libsys_t1, run_script

_SQL_UNIT_READY = False


def _ensure_clean_base() -> None:
    global _SQL_UNIT_READY
    if not _SQL_UNIT_READY:
        reset_libsys_t1()
        reset_dw_schema()
        _SQL_UNIT_READY = True


def test_dim_date_sql_leap_year_and_special_members() -> None:
    assert (ROOT / "etl" / "sql" / "00_staging_and_sequences.sql").exists(), "Missing 00_staging_and_sequences.sql"
    assert (ROOT / "etl" / "sql" / "01_dim_date.sql").exists(), "Missing 01_dim_date.sql"
    assert (ROOT / "etl" / "run_etl.py").exists(), "Missing etl/run_etl.py"

    _ensure_clean_base()
    args = ["--xlsx", str(FIXTURES / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31", "--steps", "staging,dim_date"]
    r1 = run_script("etl/run_etl.py", args)
    assert r1.returncode == 0, f"dim_date failed:\n{r1.stdout}\n{r1.stderr}"

    with connect_dw() as conn:
        specials = {r["Id_Date"]: r for r in fetch_dicts(conn, "SELECT * FROM dbo.DATE WHERE Id_Date < 0")}
        assert set(specials.keys()) == {-1, -2, -3}
        assert specials[-1]["WorkingDay"] == "Not Yet Returned"
        assert specials[-2]["WorkingDay"] == "Not Yet Settled"
        assert specials[-3]["WorkingDay"] == "Unknown"

        leap = fetch_dicts(conn, "SELECT * FROM dbo.DATE WHERE Id_Date = 20240229")
        assert len(leap) == 1
        assert leap[0]["FullDate"] == "2024-02-29"
        assert leap[0]["Year"] == 2024
        assert leap[0]["MonthNo"] == 2
        assert leap[0]["Day"] == 29
        assert leap[0]["WorkingDay"] == "Weekday"

        sat = fetch_dicts(conn, "SELECT * FROM dbo.DATE WHERE Id_Date = 20251004")
        assert len(sat) == 1
        assert sat[0]["WorkingDay"] == "Weekend"

        cnt_before = fetch_dicts(conn, "SELECT COUNT(*) AS cnt FROM dbo.DATE")[0]["cnt"]

    r2 = run_script("etl/run_etl.py", args)
    assert r2.returncode == 0, f"dim_date rerun failed:\n{r2.stdout}\n{r2.stderr}"
    with connect_dw() as conn:
        cnt_after = fetch_dicts(conn, "SELECT COUNT(*) AS cnt FROM dbo.DATE")[0]["cnt"]
    assert cnt_after == cnt_before


def test_dim_time_sql_completeness_and_idempotency() -> None:
    assert (ROOT / "etl" / "sql" / "02_dim_time.sql").exists(), "Missing 02_dim_time.sql"
    assert (ROOT / "etl" / "run_etl.py").exists(), "Missing etl/run_etl.py"

    _ensure_clean_base()
    args = ["--xlsx", str(FIXTURES / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31", "--steps", "staging,dim_time"]
    for _ in range(2):
        res = run_script("etl/run_etl.py", args)
        assert res.returncode == 0, f"dim_time failed:\n{res.stdout}\n{res.stderr}"

    with connect_dw() as conn:
        cnt = fetch_dicts(conn, "SELECT COUNT(*) AS cnt FROM dbo.TIME")[0]["cnt"]
        assert cnt == 1441
        sample = {
            r["Id_Time"]: r["TimeOfDay"]
            for r in fetch_dicts(conn, "SELECT Id_Time, TimeOfDay FROM dbo.TIME WHERE Id_Time IN (-1, 0, 930, 1415, 2000)")
        }
        assert sample == {
            -1: "Unknown",
            0: "Night",
            930: "Morning",
            1415: "Afternoon",
            2000: "Evening",
        }


def test_dim_debt_status_sql() -> None:
    assert (ROOT / "etl" / "sql" / "03_dim_debt_status.sql").exists(), "Missing 03_dim_debt_status.sql"
    assert (ROOT / "etl" / "run_etl.py").exists(), "Missing etl/run_etl.py"

    _ensure_clean_base()
    args = ["--xlsx", str(FIXTURES / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31", "--steps", "staging,dim_debt_status"]
    for _ in range(2):
        res = run_script("etl/run_etl.py", args)
        assert res.returncode == 0, f"dim_debt_status failed:\n{res.stdout}\n{res.stderr}"

    with connect_dw() as conn:
        rows = fetch_dicts(conn, "SELECT Id_DebtStatus, DebtStatus FROM dbo.DEBT_STATUS ORDER BY Id_DebtStatus")
        assert len(rows) == 3
        assert {r["DebtStatus"] for r in rows} == {"Unpaid", "Settled", "Waived"}
        unpaid = [r for r in rows if r["DebtStatus"] == "Unpaid"][0]
        assert unpaid["Id_DebtStatus"] == 1
