"""Unit tests for pure Python transforms, DataFrame cleaning, and CLI secret handling."""
from __future__ import annotations

import pandas as pd
import pytest

from tests.conftest import FIXTURES, ROOT, run_script


def test_size_category_boundaries() -> None:
    from etl.transforms import classify_size_category

    assert classify_size_category(100) == "Small"
    assert classify_size_category(149.9) == "Small"
    assert classify_size_category(150) == "Medium"
    assert classify_size_category(200) == "Medium"
    assert classify_size_category(299.9) == "Medium"
    assert classify_size_category(300) == "Large"
    assert classify_size_category(500) == "Large"

    with pytest.raises(ValueError):
        classify_size_category(0)
    with pytest.raises(ValueError):
        classify_size_category(-15)
    with pytest.raises(ValueError):
        classify_size_category(None)  # type: ignore[arg-type]


def test_opening_hours_category_boundaries() -> None:
    from etl.transforms import classify_opening_hours

    assert classify_opening_hours(40) == "Workingday (8-20)"
    assert classify_opening_hours(60) == "Workingday (8-20)"
    assert classify_opening_hours(39) == "Weekend (9-14)"
    assert classify_opening_hours(25) == "Weekend (9-14)"
    assert classify_opening_hours(0) == "Weekend (9-14)"

    with pytest.raises(ValueError):
        classify_opening_hours(-1)
    with pytest.raises(ValueError):
        classify_opening_hours(None)  # type: ignore[arg-type]


def test_clean_branches_dataframe() -> None:
    from etl.transforms import clean_branches_df

    raw = pd.DataFrame(
        [
            {"BranchID": 1, "BranchName": " Branch 1 ", "Address": " Street 1 ", "PostalCode": " 80-001 ", "UsableArea": 200, "WeeklyOpeningHours": 40},
            {"BranchID": 1, "BranchName": "Branch 1",   "Address": " Street 1B ", "PostalCode": "80-001",   "UsableArea": 300, "WeeklyOpeningHours": 40},
            {"BranchID": 2, "BranchName": " Branch 2",  "Address": "Street 2 ",   "PostalCode": "80-002",   "UsableArea": 120, "WeeklyOpeningHours": 25},
        ]
    )
    cleaned = clean_branches_df(raw)
    rows = {int(r["BranchID"]): r for r in cleaned.to_dict(orient="records")}
    assert set(rows.keys()) == {1, 2}
    assert rows[1]["BranchName"] == "Branch 1"
    assert rows[1]["Address"] == "Street 1B"
    assert rows[1]["PostalCode"] == "80-001"
    assert int(rows[1]["UsableArea"]) == 300
    assert rows[2]["BranchName"] == "Branch 2"
    assert rows[2]["Address"] == "Street 2"


def test_clean_demographics_dataframe() -> None:
    from etl.transforms import clean_demographics_df

    raw = pd.DataFrame(
        [
            {"UserCardNumber": " card0000001 ", "YearOfBirth": 1990, "Gender": " f ", "EducationLevel": " Secondary ", "EmploymentStatus": " Student "},
            {"UserCardNumber": "CARD0000001",   "YearOfBirth": 1990, "Gender": " F ", "EducationLevel": " Higher ",    "EmploymentStatus": " Employed "},
            {"UserCardNumber": " card0000002",  "YearOfBirth": None, "Gender": "   ", "EducationLevel": "",            "EmploymentStatus": "Retired"},
        ]
    )
    cleaned = clean_demographics_df(raw)
    rows = {r["UserCardNumber"]: r for r in cleaned.to_dict(orient="records")}
    assert set(rows.keys()) == {"CARD0000001", "CARD0000002"}
    assert rows["CARD0000001"]["Gender"] == "F"
    assert rows["CARD0000001"]["EducationLevel"] == "Higher"
    assert rows["CARD0000001"]["EmploymentStatus"] == "Employed"
    assert rows["CARD0000002"]["YearOfBirth"] is None
    assert rows["CARD0000002"]["Gender"] is None
    assert rows["CARD0000002"]["EducationLevel"] is None
    assert rows["CARD0000002"]["EmploymentStatus"] == "Retired"


def test_missing_password_rejected() -> None:
    res = run_script(
        "etl/run_etl.py",
        ["--xlsx", str(FIXTURES / "HQ_Library_T1.xlsx"), "--etl-date", "2025-12-31"],
        env_overrides={"MSSQL_SA_PASSWORD": None},
    )
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "MSSQL_SA_PASSWORD" in combined


def test_no_hardcoded_passwords() -> None:
    assert (ROOT / "etl" / "run_etl.py").exists(), "Missing implementation file: etl/run_etl.py"
    assert (ROOT / "experiments" / "bench_partitioning.py").exists(), "Missing implementation file: experiments/bench_partitioning.py"

    forbidden = ("StrongPassword123!", "Kaladin123@kaladin!")
    scanned = 0
    for folder in (ROOT / "etl", ROOT / "experiments"):
        for ext in ("*.py", "*.sql"):
            for path in folder.rglob(ext):
                text = path.read_text(encoding="utf-8")
                for secret in forbidden:
                    assert secret not in text, f"Hardcoded password found in {path}"
                scanned += 1
    assert scanned >= 5
