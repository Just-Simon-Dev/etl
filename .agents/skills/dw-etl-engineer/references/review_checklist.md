# Phase 5 Automated Review Checklist (read-only reviewer)

Run the full test suite (`etl_flow.py test-run`) first and include the result. Then check:

**Plan & test-freeze conformance**
- [ ] Every step in `etl/PLAN.md` is implemented; nothing extra.
- [ ] Frozen `tests/` files from Phase 3 are completely unchanged.

**Correctness**
- [ ] Idempotent: a rerun with the same snapshot and `--etl-date` adds or modifies nothing.
- [ ] SCD2 versions correct (one `IsCurrent = 1` per business key; non-overlapping `[ValidFrom, ValidTo)`; history preserved).
- [ ] Surrogate-key lookups fail loudly; zero orphan facts; all FK constraints enabled and trusted.
- [ ] Initial and incremental loads both work; returned borrowings and accumulating snapshot debts update properly.
- [ ] Transactions use `SET XACT_ABORT ON` / `TRY…CATCH`; failed load leaves no partial data.

**Quality**
- [ ] Set-based T-SQL (no row-by-row cursors); sensible indexes and partition alignment.
- [ ] No hardcoded secrets; configuration strictly via environment variables / CLI arguments.
- [ ] Python orchestrator is thin and clear; errors surface with actionable messages and non-zero exit codes.

**Output format**
`VERDICT: APPROVED | CHANGES_REQUESTED`, followed by findings as `[blocking|minor] file:line – issue – fix`.
