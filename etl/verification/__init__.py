"""Levels 1-6 automated ETL verification guardrails for LibraryDW."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

from . import level1_syntax, level2_schema, level3_security, level4_quality, level5_business, level6_output
from .core import DEFAULT_ETL_DIR, Report, load_parts

STATIC = ("syntax", "schema", "security", "data-quality", "business")
CHECKS = {
    "syntax": ("syntax",),
    "schema": ("schema",),
    "security": ("security",),
    "data-quality": ("data-quality",),
    "business": ("business",),
    "output": ("output",),
    "technical": ("syntax", "schema", "security", "data-quality"),
    "static": STATIC,
    "all": (*STATIC, "output"),
}


def run_verification(
    checks: Sequence[str] = (*STATIC, "output"),
    etl_dir: Path | None = None,
    partitioned: bool = False,
    report: Report | None = None,
) -> Report:
    rep = report or Report()
    target_dir = etl_dir if etl_dir is not None else DEFAULT_ETL_DIR

    if any(c in STATIC for c in checks):
        print(f"--- Reading ETL SQL files from {target_dir} ---")
        sql_files = sorted(target_dir.glob("*.sql"))
        if not sql_files:
            rep.fail(f"No .sql files found in {target_dir}.")
            return rep
        review_dyn = any(c in ("syntax", "schema", "security") for c in checks)
        parts = load_parts(target_dir, rep, review_dynamic=review_dyn)
        print(f"ETL files: {len(sql_files)}, embedded SQL fragments: {len(parts) - len(sql_files)}")

        if "syntax" in checks:
            print("\n--- Level 1: SQL syntax correctness ---")
            level1_syntax.check(parts, rep)
        if "schema" in checks:
            print("\n--- Level 2: Schema compliance ---")
            level2_schema.check(parts, rep, partitioned=partitioned)
        if "security" in checks:
            print("\n--- Level 3: Security & SQL injection ---")
            level3_security.check(parts, rep)
        if "data-quality" in checks:
            print("\n--- Level 4: DW data quality rules ---")
            level4_quality.check(parts, rep)
        if "business" in checks:
            print("\n--- Level 5: Business requirements & assumptions ---")
            level5_business.check(parts, rep)

    if "output" in checks:
        print("\n--- Level 6: Sandbox output correctness ---", flush=True)
        level6_output.run(rep)

    return rep
