import os
import re

import duckdb
import pandas as pd

from .base import BaseConnector

# Statements/functions that reach outside the opened database file. The connection also
# sets enable_external_access=false, which is the real control; this gives a clear
# message and covers older DuckDB builds.
_BLOCKED = re.compile(
    r"\b(ATTACH|DETACH|COPY|EXPORT|IMPORT|INSTALL|LOAD|PRAGMA|SET|CALL|CREATE|DROP|DELETE|"
    r"INSERT|UPDATE|ALTER|TRUNCATE|READ_\w+|GLOB|SNIFF_CSV|PARQUET_\w+|"
    r"CURRENT_SETTING|GETENV|DUCKDB_SETTINGS|DUCKDB_EXTENSIONS|DUCKDB_SECRETS)\b"
)
# A quoted path used as a table: SELECT * FROM '/etc/passwd'
_QUOTED_TABLE = re.compile(r"\b(FROM|JOIN)\s+'", re.IGNORECASE)


class DuckDBConnector(BaseConnector):
    """
    DuckDB is special — it can directly query:
    - Parquet files
    - CSV files (faster than pandas)
    - JSON files
    - Remote S3 files

    This makes it a universal connector for analytical workloads.
    """

    def __init__(self):
        self.connection = None

    def connect(self, path: str = ":memory:") -> None:
        """Open an existing DuckDB database read-only.

        As with SQLite, `duckdb.connect` creates a missing file rather than
        failing, and an in-memory database has no tables to browse — both
        surfaced to the user as "0 tables found" on what looked like a
        successful connection.
        """
        path = path.strip()
        if path == ":memory:":
            raise ValueError(
                "An in-memory DuckDB database is always empty. Point at a database file instead."
            )
        if not os.path.isfile(path):
            raise ValueError(
                f"No database file at {path}. Copy it into the uploads "
                f"directory (mounted at ./backend/uploads) and use the path "
                f"shown there."
            )
        self.connection = duckdb.connect(
            path, read_only=True, config={"enable_external_access": False}
        )

    def load_csv(self, file_path: str, table_name: str = "data") -> None:
        """Load CSV directly — no pandas needed, much faster"""
        self.connection.execute(
            f"CREATE TABLE {table_name} AS SELECT * FROM read_csv_auto('{file_path}')"
        )

    def execute_query(self, sql: str) -> pd.DataFrame:
        if ";" in sql.strip().rstrip(";"):
            raise ValueError("Multiple statements are not permitted")
        # Ignore string literals so a value like 'copy of report' is not a false positive; a
        # quoted *path* used as a table is caught separately by _QUOTED_TABLE on the raw text.
        without_strings = re.sub(r"'(?:[^']|'')*'", "''", sql)
        match = _BLOCKED.search(without_strings.upper())
        if match or _QUOTED_TABLE.search(sql):
            raise ValueError(
                f"'{match.group() if match else 'file path'}' is not permitted. "
                "Only SELECT queries over the connected database are allowed."
            )
        return self.connection.execute(sql).df()

    def get_schema(self) -> dict:
        tables = self.connection.execute("SHOW TABLES").fetchall()
        schema = {}
        for (table,) in tables:
            cols = self.connection.execute(f"DESCRIBE {table}").fetchall()
            schema[table] = [{"name": col[0], "type": col[1]} for col in cols]
        return schema

    def test_connection(self) -> bool:
        try:
            self.connection.execute("SELECT 1")
            return True
        except Exception:
            return False

    def disconnect(self) -> None:
        if self.connection:
            self.connection.close()
