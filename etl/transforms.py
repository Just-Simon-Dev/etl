"""Pure transformation and Excel DataFrame cleaning utilities."""
from __future__ import annotations

from typing import Any

import pandas as pd


def classify_size_category(usable_area: float | int) -> str:
    """Map usable branch area (m^2) to Small (<150), Medium (<300), or Large (>=300)."""
    if usable_area is None or isinstance(usable_area, bool):
        raise ValueError("usable_area must be a positive number, got None/bool.")
    area = float(usable_area)
    if pd.isna(area) or area <= 0:
        raise ValueError(f"usable_area must be > 0, got {usable_area!r}.")
    if area < 150:
        return "Small"
    if area < 300:
        return "Medium"
    return "Large"


def classify_opening_hours(weekly_hours: float | int) -> str:
    """Map weekly opening hours to Workingday (8-20) (>=40) or Weekend (9-14) (<40)."""
    if weekly_hours is None or isinstance(weekly_hours, bool):
        raise ValueError("weekly_hours must be a non-negative number, got None/bool.")
    hours = float(weekly_hours)
    if pd.isna(hours) or hours < 0:
        raise ValueError(f"weekly_hours must be >= 0, got {weekly_hours!r}.")
    if hours >= 40:
        return "Workingday (8-20)"
    return "Weekend (9-14)"


def _clean_optional_str(val: Any, upper: bool = False) -> str | None:
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return None
    s = str(val).strip()
    if not s:
        return None
    return s.upper() if upper else s


def _clean_optional_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool) or pd.isna(val):
        return None
    s = str(val).strip()
    if not s:
        return None
    return int(float(s))


def clean_branches_df(df: pd.DataFrame) -> pd.DataFrame:
    """Trim strings, validate numeric metrics, and deduplicate Branches_Info keeping last."""
    required = {"BranchID", "BranchName", "Address", "PostalCode", "UsableArea", "WeeklyOpeningHours"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Branches_Info missing columns: {sorted(missing)}")

    out = df.copy()
    out["BranchID"] = out["BranchID"].apply(lambda x: int(float(x)))
    for col in ("BranchName", "Address", "PostalCode"):
        out[col] = out[col].apply(lambda x: str(x).strip())
    out["UsableArea"] = out["UsableArea"].apply(float)
    out["WeeklyOpeningHours"] = out["WeeklyOpeningHours"].apply(float)
    for area in out["UsableArea"]:
        classify_size_category(area)
    for hrs in out["WeeklyOpeningHours"]:
        classify_opening_hours(hrs)

    out = out.drop_duplicates(subset=["BranchID"], keep="last").reset_index(drop=True)
    return out[["BranchID", "BranchName", "Address", "PostalCode", "UsableArea", "WeeklyOpeningHours"]]


def clean_demographics_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize UserCardNumber, trim/null-clean nullable attributes, and deduplicate keeping last."""
    required = {"UserCardNumber", "YearOfBirth", "Gender", "EducationLevel", "EmploymentStatus"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"User_Demographics missing columns: {sorted(missing)}")

    records: list[dict[str, Any]] = []
    for raw in df.to_dict(orient="records"):
        card = _clean_optional_str(raw.get("UserCardNumber"), upper=True)
        if not card:
            continue
        records.append(
            {
                "UserCardNumber": card,
                "YearOfBirth": _clean_optional_int(raw.get("YearOfBirth")),
                "Gender": _clean_optional_str(raw.get("Gender"), upper=True),
                "EducationLevel": _clean_optional_str(raw.get("EducationLevel"), upper=False),
                "EmploymentStatus": _clean_optional_str(raw.get("EmploymentStatus"), upper=False),
            }
        )

    dedup_by_card: dict[str, dict[str, Any]] = {}
    for rec in records:
        dedup_by_card[rec["UserCardNumber"]] = rec

    ordered = list(dedup_by_card.values())
    cols = ["UserCardNumber", "YearOfBirth", "Gender", "EducationLevel", "EmploymentStatus"]
    if not ordered:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame({c: pd.Series([r[c] for r in ordered], dtype=object) for c in cols})
