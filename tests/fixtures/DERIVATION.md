# Sample Batch Derivation Notes

## Snapshot T1 (`--etl-date 2025-12-31`)
- **Books (`3`):** `1` Baltic Tales (`Jan Kowalski`), `2` Warehouse Patterns (`Anna Nowak`), `3` Gdansk Mystery (`Piotr Wisniewski`).
- **Branches (`2`):**
  - `Branch 1`: `UsableArea = 200` (`150 <= 200 < 300` -> `Medium`), `WeeklyOpeningHours = 40` (`>= 40` -> `Workingday (8-20)`). Leading/trailing spaces in Excel (`" Branch 1 "`, `" Street 1 "`) are trimmed.
  - `Branch 2`: `UsableArea = 120` (`< 150` -> `Small`), `WeeklyOpeningHours = 25` (`< 40` -> `Weekend (9-14)`).
- **Users (`4`):** `CARD0000001..4` (`"card0000001 "` in Excel normalized to `"CARD0000001"`). All have `ValidFrom = RegistrationDate`, `ValidTo = '9999-12-31'`, `IsCurrent = 1`.
- **Borrowings (`4`, all in Partition 4 `[20250101, 20260101)`):**
  - `101`: `2025-10-04` (Sat, Weekend) -> `2025-10-20` (due `2025-11-03`): `LoanDurationDays = 16`, `OverdueDays = 0`.
  - `102`: `2025-10-15` (Wed, Weekday) -> `2025-11-24` (due `2025-11-14`): `LoanDurationDays = 40`, `OverdueDays = 10`.
  - `103`: `2025-11-01` (Sat, Weekend) -> open (`NULL`, due `2025-12-01`): `Id_ReturnDate = -1`, `LoanDurationDays = NULL`, `OverdueDays = NULL`.
  - `104`: `2025-11-10` (Mon, Weekday) -> `2025-12-10` (due `2025-12-10`): `LoanDurationDays = 30`, `OverdueDays = 0`.
- **Debts (`2`):**
  - `102`: `Settled`, `DebtStartDate = 2025-11-15`, notified `2025-11-15 09:30` (`930`), settled `2025-11-25 14:15` (`1415`), `OverdueDays = 10`, `SettledFineEUR = 3.00`, `FineAmountEUR = 3.00`, `OutstandingFineEUR = 0.00`, `ResolutionDays = 10`.
  - `103`: `Unpaid` at `2025-12-31`, `DebtStartDate = 2025-12-02`, notified `2025-12-02 08:05` (`805`), `Id_ReturnDate = -1`, `Id_SettlementDate = -2`, `Id_SettlementTime = -1`, `OverdueDays = 2025-12-31 - 2025-12-01 = 30`, `FineAmountEUR = 30 * 0.30 = 9.00`, `OutstandingFineEUR = 9.00`, `ResolutionDays = NULL`.

## Snapshot T2 (`--scd-date 2026-01-01 --etl-date 2026-11-30`)
- **Branch SCD1:** `Branch 1` `UsableArea: 200 -> 300` -> `SizeCategory` overwritten in place from `Medium` to `Large` (`LIBRARY_BRANCH` count remains `2`).
- **User SCD2 + new users (`7` rows across `6` cards):**
  - `CARD0000002` changes `Secondary/Student -> Higher/Employed` on `2026-01-01`: v1 closed (`ValidTo = '2026-01-01'`, `IsCurrent = 0`), v2 opened (`ValidFrom = '2026-01-01'`, `ValidTo = '9999-12-31'`, `IsCurrent = 1`).
  - `CARD0000005` (`2026-06-01`) and `CARD0000006` (`2026-08-15`, `EducationLevel = NULL`) inserted.
- **Borrowing & Debt updates + 2026 Q4 rows (Partition 5 `>= 20260101`):**
  - `103` returned `2026-01-10`: `LoanDurationDays = 70`, `OverdueDays = 40`, `Id_ReturnDate = 20260110`; Debt `103` updated to `Settled` on `2026-01-12 11:20` (`1120`), `FineAmountEUR = SettledFineEUR = 12.00`, `OutstandingFineEUR = 0.00`, `ResolutionDays = 41`.
  - `105`: `CARD0000002` on `2026-10-10` (Sat, Weekend) -> resolves to **v2** (`ValidFrom = '2026-01-01'`), while `102` (`2025-10-15`) still points to **v1** (`ValidFrom = '2023-05-15'`). `LoanDurationDays = 15`, `OverdueDays = 0`.
  - `106`: `CARD0000005` on `2026-10-05` (due `2026-11-04`, open) -> `Unpaid` debt at `2026-11-30`: `OverdueDays = 26`, `FineAmountEUR = OutstandingFineEUR = 7.80`.
  - `107`: `CARD0000006` on `2026-10-01` (due `2026-10-31`, returned `2026-11-05`) -> `Waived` debt settled `2026-11-06 12:00`: `OverdueDays = 5`, `FineAmountEUR = 0.00`, `OutstandingFineEUR = 0.00`, `ResolutionDays = 5`.
- **Totals after T2:** `BOOK_BORROWING = 7` (4 in Partition 4, 3 in Partition 5), `DEBT = 4` (`3.00 + 12.00 + 7.80 + 0.00 = 22.80` total fine, `7.80` outstanding), `FLAT_BOOK_BORROWING = 7` (`3` weekend borrowings: `101, 103, 105`).
