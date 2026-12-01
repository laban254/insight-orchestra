import os
import re

import duckdb
import pandas as pd

from .base import BaseConnector

# Defense in depth on top of the engine-level lock below: a statement must be a single SELECT
# (optionally with a CTE), and may not call the functions that touch files or the network.
_ALLOWED_START = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)
_BLOCKED = re.compile(
    r"\b(read_[a-z_]+|glob|copy|attach|detach|install|load|export|import|pragma|set|call|"
    r"create|drop|alter|insert|update|delete|truncate|checkpoint|vacuum|http_[a-z_]+|"
    r"parquet_[a-z_]+|sniff_csv|iceberg_[a-z_]+|delta_scan|query_table|query)\s*\(?",
    re.IGNORECASE,
)


def check_select_only(sql: str) -> None:
    """Raise ValueError unless `sql` is one read-only SELECT/WITH statement."""
    body = sql.strip().rstrip(";")
    if ";" in body:
        raise ValueError("Multiple statements are not permitted")
    if not _ALLOWED_START.match(body):
        raise ValueError("Only SELECT queries are permitted")
    # Ignore string literals so a value like 'copy of report' isn't a false positive.
    without_strings = re.sub(r"'(?:[^']|'')*'", "''", body)
    match = _BLOCKED.search(without_strings)
    if match:
        raise ValueError(f"'{match.group(1)}' is not permitted. Only SELECT queries are allowed.")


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
        self.connection = duckdb.connect(path, read_only=True)
        # The real control: with external access off, DuckDB cannot read or write any other file
        # (read_csv('/etc/passwd'), COPY ... TO, glob, ATTACH) or reach the network, and the
        # configuration is then locked so a query cannot turn it back on.
        self.connection.execute("SET enable_external_access=false")
        self.connection.execute("SET lock_configuration=true")

    def execute_query(self, sql: str) -> pd.DataFrame:
        check_select_only(sql)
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
