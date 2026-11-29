"""Shared test helpers and database utilities for unit, e2e, and benchmark tests."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _pick_odbc_driver() -> str:
    import pyodbc

    drivers = pyodbc.drivers()
    for candidate in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if candidate in drivers:
            return candidate
    raise AssertionError(f"No Microsoft SQL Server ODBC driver installed. Found: {drivers}")


def get_test_env(overrides: dict[str, str | None] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("SOURCE_HOST", "localhost")
    env.setdefault("SOURCE_PORT", "14331")
    env.setdefault("SOURCE_DB", "LibSys")
    env.setdefault("DW_HOST", "localhost")
    env.setdefault("DW_PORT", "14332")
    env.setdefault("DW_DB", "LibraryDW")
    env.setdefault("CUBE_URL", "http://localhost:4001")
    env["PYTHONPATH"] = str(ROOT)
    if overrides:
        for k, v in overrides.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    return env


def connect_db(host: str, port: str | int, database: str = "master"):
    import pyodbc

    password = os.environ.get("MSSQL_SA_PASSWORD")
    assert password, "MSSQL_SA_PASSWORD environment variable must be set to run DB tests."
    user = os.environ.get("MSSQL_USER", "sa")
    driver = _pick_odbc_driver()
    conn_str = (
        f"DRIVER={{{driver}}};"
        f"SERVER={host},{port};"
        f"DATABASE={database};"
        f"UID={user};"
        f"PWD={password};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, autocommit=True, timeout=15)


def connect_source(database: str = "LibSys"):
    env = get_test_env()
    return connect_db(env["SOURCE_HOST"], env["SOURCE_PORT"], database)


def connect_dw(database: str = "LibraryDW"):
    env = get_test_env()
    return connect_db(env["DW_HOST"], env["DW_PORT"], database)


def exec_sql_file(conn, sql_path: Path) -> None:
    text = sql_path.read_text(encoding="utf-8")
    batches = [b.strip() for b in re.split(r"^\s*GO\s*$", text, flags=re.MULTILINE | re.IGNORECASE) if b.strip()]
    cur = conn.cursor()
    for batch in batches:
        cur.execute(batch)


def reset_libsys_t1() -> None:
    with connect_source("master") as conn:
        exec_sql_file(conn, ROOT / "scripts" / "create_schema.sql")
        exec_sql_file(conn, FIXTURES / "libsys_t1.sql")


def apply_libsys_t2() -> None:
    with connect_source("LibSys") as conn:
        exec_sql_file(conn, FIXTURES / "libsys_t2.sql")


def reset_dw_schema() -> None:
    with connect_dw("master") as conn:
        cur = conn.cursor()
        cur.execute(
            """
            IF DB_ID('LibraryDW') IS NOT NULL
            BEGIN
                ALTER DATABASE LibraryDW SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
                DROP DATABASE LibraryDW;
            END
            """
        )
        exec_sql_file(conn, ROOT / "dw_sql" / "01_create_dw_schema.sql")
        exec_sql_file(conn, ROOT / "dw_sql" / "03_flat_tables_and_views.sql")
        exec_sql_file(conn, ROOT / "dw_sql" / "04_partitioning_and_indexes.sql")


def run_script(
    rel_path: str,
    args: list[str],
    env_overrides: dict[str, str | None] | None = None,
) -> subprocess.CompletedProcess[str]:
    script = ROOT / rel_path
    assert script.exists(), f"Missing implementation file: {rel_path}"
    env = get_test_env(env_overrides)
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _norm(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, Decimal):
        return round(float(val), 2)
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, date):
        return val.isoformat()
    return val


def fetch_dicts(conn, query: str) -> list[dict[str, Any]]:
    cur = conn.cursor()
    cur.execute(query)
    cols = [d[0] for d in cur.description]
    return [{c: _norm(v) for c, v in zip(cols, row)} for row in cur.fetchall()]


def load_expected(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "expected" / name).read_text(encoding="utf-8"))
