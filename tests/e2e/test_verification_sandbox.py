"""End-to-end tests for Task 5 Part II Level 6 sandbox output verification."""
from __future__ import annotations

from tests.conftest import ROOT


def test_verify_compose_file_and_level6_end_to_end() -> None:
    assert (ROOT / "docker-compose.verify.yml").exists(), "Missing docker-compose.verify.yml"
    assert (ROOT / "etl" / "verification" / "__main__.py").exists(), "Missing etl/verification/__main__.py"

    from etl.verification import run_verification

    report = run_verification(checks=("output",))
    assert report.errors == 0, f"Level 6 output verification reported FAILs: {report.fails}"
    assert len(report.passes) >= 8, f"Expected full multi-batch assertions in Level 6, got {len(report.passes)}"


def test_level6_detects_logic_bug_invisible_to_static_levels() -> None:
    assert (ROOT / "etl" / "verification" / "__init__.py").exists(), "Missing etl/verification/__init__.py"

    from etl.verification.core import Report
    from etl.verification.level6_output import connect_verify_dw, verify_batch_state

    with connect_verify_dw() as dw_conn:
        cur = dw_conn.cursor()
        # Simulate a runtime SCD2 bug (both versions marked IsCurrent=1) that passes static AST syntax/schema checks
        cur.execute("UPDATE dbo.LIBRARY_USER SET IsCurrent = 1 WHERE UserCardNumber = 'CARD0000002'")
        try:
            bad_report = Report()
            verify_batch_state(dw_conn, second_batch=True, report=bad_report)
            assert bad_report.errors >= 1, "Level 6 must report FAIL when SCD2 IsCurrent flags are wrong"
        finally:
            cur.execute(
                "UPDATE dbo.LIBRARY_USER SET IsCurrent = 0 "
                "WHERE UserCardNumber = 'CARD0000002' AND CAST(ValidFrom AS DATE) = '2023-05-15'"
            )
