# Lessons learned (feeds Phase 5 updates to rules / best practices / skills)

Format: `- [date] what went wrong → rule to add`

- [2026-11-29 12:51] Do not treat answers to Phase 1 clarifying questions as Phase 1 approval, and never draft Phase 2 artifacts (TEST_PLAN.md) or run 'approve --phase 1' until the human explicitly approves Phase 1.
- [2026-11-29 13:06] In Phase 2, present etl/TEST_PLAN.md (and sample batch derivation) to the human for review BEFORE generating the pytest files under tests/, then write and run the red-state tests once the test plan is confirmed.
- [2026-11-29 13:44] In pyodbc test helpers, drain cursor result sets (while cur.nextset(): pass; cur.close()) or enable MARS_Connection=yes after ALTER DATABASE ... WITH ROLLBACK IMMEDIATE, and configure Cube's MSSQL tarn pool with min:0 + short idleTimeoutMillis in test environments so idle connections do not block or emit rollback result sets during DB resets. Also quote reserved T-SQL words like [RowCount].
