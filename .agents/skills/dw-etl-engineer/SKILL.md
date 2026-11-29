---
name: dw-etl-engineer
description: >-
  Six-phase, test-first workflow for building an ETL pipeline into a data
  warehouse (default stack: pytest + Docker Compose, Python orchestrating T-SQL
  on SQL Server, Cube semantic layer). Separate human gates for ETL plan, test
  plan, test implementation (frozen red tests), and final code review; automatic
  implement/review loop with a subagent reviewer; ends with self-improvement of
  rules and skills. Use when asked to design, build or redo an ETL / data
  warehouse load (e.g. Task 5 ETL, SCD2, initial and incremental loads) from
  requirement PDFs and source data.
---

# DW ETL Engineer

## Overview
Six phases. Phases **1, 2, 3, and 6** are strict **human gates**; phases **4 and 5** form an **automatic loop**.

```
1 ETL Plan ⇄ human ──► 2 Test Plan ⇄ human ──► 3 Test Code (red) ⇄ human ──► 4 Implement ⇄ 5 Auto Review (max 5) ──► 6 Human Review ──► update rules/skills
```
State is enforced by `scripts/etl_flow.py`:
- **Never advance past phase 1, 2, 3, or 6 without explicit human approval** (`approve --phase N`).
- **Answers to clarifying questions are NOT approvals** — apply the answers, re-present the artifact, and wait for an explicit "approve".
- **Do NOT write `tests/` code in Phase 2** — Phase 2 is strictly for `etl/TEST_PLAN.md` and sample-batch design; test code is written only in Phase 3 after `TEST_PLAN.md` is approved.

## Dependencies
No installed skill overlaps. Inputs are the workspace PDFs (`docs/`), source data (`data/`), `dw_sql/` and `cube/`. Phase 6 edits rules/skills; see the `agy-customizations` and `plugin` skills for locations.
Default stack unless the human says otherwise: **pytest + Docker Compose, Python + T-SQL, SQL Server, Cube**.

## Quick Start
```
uv run .agents/skills/dw-etl-engineer/scripts/etl_flow.py init --output out.json
uv run .agents/skills/dw-etl-engineer/scripts/etl_flow.py state --output state.json
```

## Workflow

### Phase 1: ETL Plan (human gate, loops on corrections)
1. Read every relevant PDF (task instruction, DW design, requirements) and inspect the source data. Extract hard requirements (initial + incremental load, SCD2, calendar/time dims, flat tables, verification, deliverables).
2. Write `etl/PLAN.md` from `references/plan_template.md`: sources and extraction; cleaning rules; transformations (SCD2 logic, surrogate-key lookups); target load order; incremental key; idempotency; verification; open questions. Do **not** draft `TEST_PLAN.md` yet.
3. Present `etl/PLAN.md` (with sufficient context on every question so the human never has to guess internal file names) and **wait**. Apply corrections and re-present until the human explicitly approves Phase 1.
4. On explicit approval run `etl_flow.py approve --phase 1`.

### Phase 2: Test Plan (human gate, loops on corrections — NO test code yet)
1. Design a **small sample batch** of source data and work out by hand the exact expected warehouse content (row counts, SCD1/SCD2 versions, measure totals) with a clear derivation note.
2. Write `etl/TEST_PLAN.md` (`references/test_plan_template.md`) covering: sample batch & expected results, planned unit tests, planned e2e tests (initial load, incremental load, point-in-time SCD2, rerun idempotency, Cube semantic-layer queries), any benchmarks/experiments, and the planned Docker test stack.
3. **Stop before writing any `.py` test files under `tests/`.** Present `etl/TEST_PLAN.md` and **wait** for human review and corrections.
4. On explicit approval run `etl_flow.py approve --phase 2`.

### Phase 3: Test Implementation (human gate, loops on corrections)
1. Implement the approved `etl/TEST_PLAN.md`: sample-batch fixtures (`tests/fixtures/`), `docker-compose.test.yml` (`references/compose_test_template.yml`), and the `pytest` unit/e2e/experiment suites under `tests/`.
2. Run `etl_flow.py test-run`: tests must be collected cleanly and fail **red for the right reason** (`FAILED` due to missing ETL implementation, **not** pytest `ERROR`s or syntax/setup crashes). Record the red-state summary in `etl/TEST_PLAN.md`.
3. Present the generated test files and red-state output to the human. Apply any requested test adjustments.
4. On explicit approval run `etl_flow.py approve --phase 3`. After this point **all files under `tests/` are frozen**.

### Phase 4: ETL Implementation (automatic, no human prompts)
1. Run `etl_flow.py iterate` first (requires phases 1–3 approved; increments the counter and exits `1` above the limit of `5`).
2. Implement `etl/PLAN.md`: Python orchestrator calling numbered T-SQL scripts, transactional (`BEGIN TRY`, `XACT_ABORT`), idempotent, strict FK lookups, no hardcoded secrets (env vars only).
3. Start/use the test stack (`test-up`) and run `test-run` until green locally. **Never edit frozen tests**; if a test issue is suspected, log it via `lesson --text` and surface it at the next human gate.

### Phase 5: Automated Review (automatic, subagent)
1. Invoke a **read-only subagent** with `references/review_checklist.md`, `etl/PLAN.md`, `etl/TEST_PLAN.md`, and the diff. It must verify frozen tests were untouched and run `test-run`.
2. Verdict `APPROVED` only if all tests are green **and** zero blocking findings remain; then advance to Phase 6 (`etl_flow.py ready-for-human`). Otherwise `CHANGES_REQUESTED` with concrete findings → loop back to Phase 4 (`4 ↔ 5`).
3. If the iteration limit (`5`) is reached without `APPROVED`, stop and ask the human for guidance.

### Phase 6: Human Review & Self-Improvement (human gate)
1. Present the summary: implemented files, test & benchmark results, iteration count, and subagent review report.
2. Apply any code corrections requested by the human and re-run `test-run`.
3. After explicit approval (`approve --phase 6`), review `lessons.md` and update best-practices, rules, and skill files (including this one) so mistakes made during the session cannot recur. Show the human the diff of those updates.

## Utility Scripts
Run with `uv run`. Every command requires `--output FILE`.
| Command | Purpose |
|---|---|
| `init` | scaffold `etl/PLAN.md`, `lessons.md`, `tests/` dirs, and `.etl_flow_state.json` |
| `state` | write the current state (`phase`, `iteration`, `approvals`) |
| `approve --phase N` | record human approval for gate `1`, `2`, `3`, or `6` (advances the phase) |
| `test-up` / `test-down` | start / stop `docker-compose.test.yml` |
| `test-run` | run `pytest tests` (requires Phase 2 approved), write JUnit XML, exit `1` if red |
| `iterate` | count a `4 ↔ 5` iteration (requires Phase 3 approved); exit `1` above limit (`5`) |
| `ready-for-human` | transition from Phase 4/5 loop to Phase 6 once tests are green & review `APPROVED` |
| `lesson --text T` | append a lesson learned to `lessons.md` |

## Common Mistakes
- Treating answers to clarifying questions as gate approval.
- Writing `TEST_PLAN.md` in Phase 1, or writing `tests/*.py` code in Phase 2 before `TEST_PLAN.md` is approved.
- Putting assertions inside `@pytest.fixture` setup where red state produces pytest `ERROR` instead of `FAILED`.
- Editing frozen tests in Phase 4 to make them pass, or skipping the real `test-run` in Phase 5.
