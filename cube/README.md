# Public Library Network Data Warehouse (`LibraryDW`)

## Folder Structure
- `dw_sql/` — SQL Server Data Warehouse scripts (`01`–`06`)
- `cube/schema/` — Active Cube folder (`cubes/` and `views/`) loaded by `cube-core` (`http://localhost:4000`)
- `cube/non_partitioned/` — Full `cubes/` and `views/` for the non-partitioned tables
- `cube/partitioned/` — Full `cubes/` and `views/` for the `*_PARTITIONED` tables
- `cube/queries/playground_queries.json` — Ready-to-paste Cube Playground JSON queries (`B1–B5`, `D1–D5`)

## Switching Between Non-Partitioned and Partitioned
Copy the contents (`cubes/` and `views/`) from either `cube/non_partitioned/` or `cube/partitioned/` into `cube/schema/`, then refresh `http://localhost:4000`.
