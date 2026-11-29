"""Partitioned vs. non-partitioned parity and query timing / I/O benchmark tests."""
from __future__ import annotations

import json
from pathlib import Path

from tests.conftest import ROOT, connect_dw, fetch_dicts, run_script
from tests.e2e.test_etl_pipeline import _PipelineState


def test_partitioned_tables_match_non_partitioned() -> None:
    assert (ROOT / "etl" / "run_etl.py").exists(), "Missing implementation file: etl/run_etl.py"
    assert (ROOT / "experiments" / "bench_partitioning.py").exists(), "Missing implementation file: experiments/bench_partitioning.py"

    _PipelineState.ensure_t2_rerun()
    with connect_dw() as conn:
        for base, part in (
            ("BOOK_BORROWING", "BOOK_BORROWING_PARTITIONED"),
            ("DEBT", "DEBT_PARTITIONED"),
            ("FLAT_BOOK_BORROWING", "FLAT_BOOK_BORROWING_PARTITIONED"),
        ):
            base_rows = fetch_dicts(conn, f"SELECT * FROM dbo.{base} ORDER BY BorrowID")
            part_rows = fetch_dicts(conn, f"SELECT * FROM dbo.{part} ORDER BY BorrowID")
            assert part_rows == base_rows, f"Mismatch between {base} and {part}"

        partitions = {
            r["partition_number"]: r["rows"]
            for r in fetch_dicts(
                conn,
                """
                SELECT p.partition_number, p.rows
                FROM sys.partitions p
                WHERE p.object_id = OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED')
                  AND p.index_id IN (0, 1)
                """,
            )
        }
        assert partitions.get(4) == 4, f"Expected 4 rows in 2025 Partition #4, got {partitions}"
        assert partitions.get(5) == 3, f"Expected 3 rows in 2026 Partition #5, got {partitions}"


def test_partitioning_timing_experiment_and_report(tmp_path: Path) -> None:
    assert (ROOT / "experiments" / "bench_partitioning.py").exists(), "Missing implementation file: experiments/bench_partitioning.py"
    _PipelineState.ensure_t2_rerun()

    out_json = ROOT / "reports" / "partitioning_benchmark.json"
    out_md = ROOT / "reports" / "partitioning_benchmark.md"
    res = run_script(
        "experiments/bench_partitioning.py",
        [
            "--warmup",
            "1",
            "--repeats",
            "5",
            "--output-json",
            str(out_json),
            "--output-md",
            str(out_md),
        ],
    )
    assert res.returncode == 0, f"bench_partitioning.py failed:\n{res.stdout}\n{res.stderr}"
    assert out_json.exists() and out_json.stat().st_size > 0
    assert out_md.exists() and out_md.stat().st_size > 0

    report = json.loads(out_json.read_text(encoding="utf-8"))
    queries = report["queries"]
    expected_keys = {
        "Q1_borrowing_2026_q4",
        "Q2_unpaid_debt_2026",
        "Q3_flat_2026_by_genre",
        "Q4_full_scan_weekday_weekend",
        "Q5_selective_book_lookup",
    }
    assert expected_keys.issubset(set(queries.keys()))

    for q_key in expected_keys:
        q = queries[q_key]
        assert q["results_match"] is True, f"Query variants returned different results for {q_key}"
        assert len(q["variants"]) >= 2
        for v_name, metrics in q["variants"].items():
            for metric_name in ("cold_ms", "warm_median_ms", "warm_min_ms", "warm_max_ms", "logical_reads", "cpu_ms"):
                assert metric_name in metrics, f"Missing {metric_name} in {q_key}.{v_name}"
                assert metrics[metric_name] >= 0

    assert queries["Q1_borrowing_2026_q4"]["variants"]["partitioned"]["scanned_partitions"] == [5]
    assert queries["Q2_unpaid_debt_2026"]["variants"]["partitioned"]["scanned_partitions"] == [5]
