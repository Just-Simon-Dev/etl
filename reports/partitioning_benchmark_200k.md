# Partitioned vs. Non-Partitioned Performance Benchmark

- **Total `BOOK_BORROWING` rows:** `200,000`
- **Total `DEBT` rows:** `10,000`
- **Warmup runs per variant:** `2` | **Measured warm runs:** `10`

## 1. Partition Row Distribution

| Table | Partition # | Lower Boundary (Inclusive) | Rows |
|---|---:|---|---:|
| `BOOK_BORROWING_PARTITIONED` | 1 | `< MIN` | 0 |
| `BOOK_BORROWING_PARTITIONED` | 2 | `20230101` | 50,000 |
| `BOOK_BORROWING_PARTITIONED` | 3 | `20240101` | 50,000 |
| `BOOK_BORROWING_PARTITIONED` | 4 | `20250101` | 50,000 |
| `BOOK_BORROWING_PARTITIONED` | 5 | `20260101` | 50,000 |
| `DEBT_PARTITIONED` | 1 | `< MIN` | 0 |
| `DEBT_PARTITIONED` | 2 | `20230101` | 2,362 |
| `DEBT_PARTITIONED` | 3 | `20240101` | 2,499 |
| `DEBT_PARTITIONED` | 4 | `20250101` | 2,500 |
| `DEBT_PARTITIONED` | 5 | `20260101` | 2,639 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 1 | `< MIN` | 0 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 2 | `Jan  1 2023` | 50,000 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 3 | `Jan  1 2024` | 50,000 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 4 | `Jan  1 2025` | 50,000 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 5 | `Jan  1 2026` | 50,000 |

## 2. Query Timing & Logical I/O Comparison

| Query | Variant | Cold (ms) | Warm Median (ms) | Min–Max (ms) | Logical Reads | CPU (ms) | Partitions Scanned | Results Match |
|---|---|---:|---:|---:|---:|---:|---|---|
| `Q1_borrowing_2026_q4` | `non_partitioned` | 11.45 | **2.21** | 2.11–3.01 | 96 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q1_borrowing_2026_q4` | `partitioned` | 137.06 | **2.24** | 2.10–3.00 | 127 | 3 | `5` | `YES` |
| `Q2_unpaid_debt_2026` | `non_partitioned` | 5.59 | **0.52** | 0.48–0.71 | 3 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q2_unpaid_debt_2026` | `partitioned` | 17.54 | **0.47** | 0.44–0.65 | 3 | 0 | `5` | `YES` |
| `Q3_flat_2026_by_genre` | `view` | 50.32 | **16.58** | 15.99–18.47 | 502 | 13 | `N/A (unpartitioned)` | `YES` |
| `Q3_flat_2026_by_genre` | `non_partitioned` | 135.34 | **12.23** | 11.62–13.53 | 436 | 10 | `N/A (unpartitioned)` | `YES` |
| `Q3_flat_2026_by_genre` | `partitioned` | 115.23 | **13.38** | 12.24–14.13 | 684 | 12 | `5` | `YES` |
| `Q4_full_scan_weekday_weekend` | `non_partitioned` | 43.32 | **21.11** | 19.65–21.87 | 888 | 19 | `N/A (unpartitioned)` | `YES` |
| `Q4_full_scan_weekday_weekend` | `partitioned` | 38.65 | **21.05** | 20.06–22.49 | 1,416 | 16 | `1, 2, 3, 4, 5` | `YES` |
| `Q5_selective_book_lookup` | `non_partitioned` | 14.93 | **0.88** | 0.74–1.39 | 311 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q5_selective_book_lookup` | `partitioned` | 23.01 | **11.03** | 10.22–12.05 | 878 | 8 | `1, 2, 3, 4, 5` | `YES` |

## 3. Key Takeaways

- **Date-range filtered queries (`Q1`, `Q2`, `Q3`):** Yearly `RANGE RIGHT` partitioning restricts SQL Server to scanning only the qualifying yearly partition(s) (`Partition #5` for 2026), reducing scanned pages as historical partitions grow.
- **Materialized flat table vs. live view (`Q3`):** Querying `FLAT_BOOK_BORROWING` / `FLAT_BOOK_BORROWING_PARTITIONED` avoids the runtime 8-table join performed by `FLAT_BOOK_BORROWING_VIEW`.
- **Full-history & non-aligned lookups (`Q4`, `Q5`):** When queries omit a predicate on the partitioning column (`Id_BorrowDate` / `Id_DebtStartDate`), SQL Server must touch all partitions; non-partitioned composite indexes (`IX_BB_Book_BorrowDate`) can require fewer index probes for single-book lookups.
