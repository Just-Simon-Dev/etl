# Test Plan

## Sample batch
- Location of fixtures:
- Hand-derived expected result (show the derivation):
  | Table | Expected rows | Key checks |
  |---|---|---|

## Unit tests (`tests/unit/`)
| Test | Target | Input | Expected |
|---|---|---|---|

## E2E tests (`tests/e2e/`)
- Initial load → compare with expected tables
- Incremental load (T2) → new rows only, SCD2 versions closed/opened correctly
- Rerun without changes → zero changes (idempotency)
- Semantic layer (Cube): queries return expected measures

## Test environment (`docker-compose.test.yml`)
- Services: source DB(s), source files, ETL container, warehouse DB, Cube
- Startup/health checks, teardown (`down -v`)

## Red-state evidence
(output of the first `test-run`, showing tests fail because the feature is missing)
