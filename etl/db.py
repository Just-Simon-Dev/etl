"""Database configuration, pyodbc connection management, and T-SQL batch execution."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import pyodbc


@dataclass(frozen=True)
class DbSettings:
    user: str
    password: str
    source_host: str
    source_port: int
    source_db: str
    dw_host: str
    dw_port: int
    dw_db: str

    @property
    def same_instance(self) -> bool:
        return self.source_host.lower() == self.dw_host.lower() and self.source_port == self.dw_port


def load_db_settings() -> DbSettings:
    password = os.environ.get("MSSQL_SA_PASSWORD", "").strip()
    if not password:
        raise RuntimeError("Environment variable MSSQL_SA_PASSWORD is required and must not be empty.")
    return DbSettings(
        user=os.environ.get("MSSQL_USER", "sa"),
        password=password,
        source_host=os.environ.get("SOURCE_HOST", "localhost"),
        source_port=int(os.environ.get("SOURCE_PORT", "1433")),
        source_db=os.environ.get("SOURCE_DB", "LibSys"),
        dw_host=os.environ.get("DW_HOST", "localhost"),
        dw_port=int(os.environ.get("DW_PORT", "1433")),
        dw_db=os.environ.get("DW_DB", "LibraryDW"),
    )


def pick_odbc_driver() -> str:
    drivers = pyodbc.drivers()
    for candidate in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if candidate in drivers:
            return candidate
    raise RuntimeError(f"No Microsoft SQL Server ODBC driver installed. Available drivers: {drivers}")


def connect_mssql(host: str, port: int, database: str, user: str, password: str, autocommit: bool = True) -> pyodbc.Connection:
    driver = pick_odbc_driver()
    conn_str = (
        f"DRIVER={{{driver}}};"
        f"SERVER={host},{port};"
        f"DATABASE={database};"
        f"UID={user};"
        f"PWD={password};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, autocommit=autocommit, timeout=30)


def connect_source(settings: DbSettings, database: str | None = None, autocommit: bool = True) -> pyodbc.Connection:
    return connect_mssql(
        settings.source_host,
        settings.source_port,
        database or settings.source_db,
        settings.user,
        settings.password,
        autocommit=autocommit,
    )


def connect_dw(settings: DbSettings, database: str | None = None, autocommit: bool = True) -> pyodbc.Connection:
    return connect_mssql(
        settings.dw_host,
        settings.dw_port,
        database or settings.dw_db,
        settings.user,
        settings.password,
        autocommit=autocommit,
    )


def split_sql_batches(sql_text: str) -> list[str]:
    return [b.strip() for b in re.split(r"^\s*GO\s*$", sql_text, flags=re.MULTILINE | re.IGNORECASE) if b.strip()]


def execute_sql_script(conn: pyodbc.Connection, sql_path: Path, variables: dict[str, str] | None = None) -> int:
    text = sql_path.read_text(encoding="utf-8")
    total_rows = 0
    cur = conn.cursor()
    if variables:
        for key, value in variables.items():
            cur.execute("EXEC sys.sp_set_session_context @key = ?, @value = ?;", (key, str(value)))
    for batch in split_sql_batches(text):
        cur.execute(batch)
        if cur.rowcount and cur.rowcount > 0:
            total_rows += cur.rowcount
        while cur.nextset():
            pass
    cur.close()
    return total_rows
