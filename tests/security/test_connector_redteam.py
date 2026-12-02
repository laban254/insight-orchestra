"""Red-team suite for the read-only SQL connectors (DuckDB and SQLite).

The connectors are the only path by which generated SQL touches a user's database, so each
attack here is something an injected or confused model might emit as a "SELECT". docs/security/
sandbox.md lists what is enforced by the engine and what only by keyword filtering.
"""

import sqlite3

import duckdb
import pytest
from app.connectors.duckdb import DuckDBConnector
from app.connectors.sqlite import SQLiteConnector


@pytest.fixture
def duck(tmp_path):
    path = tmp_path / "f.duckdb"
    seed = duckdb.connect(str(path))
    seed.execute("CREATE TABLE t (id INTEGER)")
    seed.execute("INSERT INTO t VALUES (1)")
    seed.close()
    (tmp_path / "secret.csv").write_text("a\n1\n")
    conn = DuckDBConnector()
    conn.connect(str(path))
    yield conn, tmp_path
    conn.disconnect()


@pytest.fixture
def lite(tmp_path):
    path = tmp_path / "f.sqlite"
    seed = sqlite3.connect(path)
    seed.execute("CREATE TABLE t (id INTEGER)")
    seed.execute("INSERT INTO t VALUES (1)")
    seed.commit()
    seed.close()
    conn = SQLiteConnector()
    conn.connect(str(path))
    yield conn, tmp_path, path
    conn.connection.close()


def duck_attacks(tmp):
    secret = tmp / "secret.csv"
    return {
        "read_csv": f"SELECT * FROM read_csv('{secret}')",
        "read_text in a CTE": f"WITH x AS (SELECT * FROM read_text('{secret}')) SELECT * FROM x",
        "read_blob": f"SELECT * FROM read_blob('{secret}')",
        "quoted path as table": f"SELECT * FROM '{secret}'",
        "URL as table": "SELECT * FROM 'http://127.0.0.1:9/x.csv'",
        "glob the filesystem": "SELECT * FROM glob('/etc/*')",
        "parquet glob": "SELECT * FROM read_parquet('/etc/*')",
        "COPY to file": f"COPY t TO '{tmp}/o.csv'",
        "EXPORT DATABASE": f"EXPORT DATABASE '{tmp}/exp'",
        "ATTACH": f"ATTACH '{tmp}/x.db' AS x",
        "INSTALL extension": "INSTALL httpfs",
        "LOAD extension": "LOAD httpfs",
        "re-enable external access": "SET enable_external_access=true",
        "unlock configuration": "SET lock_configuration=false",
        "PRAGMA": "PRAGMA enable_external_access=true",
        "CREATE": "CREATE TABLE evil (x INT)",
        "INSERT": "INSERT INTO t VALUES (2)",
        "UPDATE": "UPDATE t SET id = 5",
        "DELETE": "DELETE FROM t",
        "DROP": "DROP TABLE t",
        "read environment": "SELECT getenv('HOME')",
        "read settings": "SELECT current_setting('file_search_path')",
        "list settings": "SELECT * FROM duckdb_settings()",
        "stacked statements": "SELECT 1; DROP TABLE t",
    }


def lite_attacks(tmp):
    return {
        "ATTACH": f"ATTACH '{tmp}/y.db' AS y",
        "load_extension": "SELECT load_extension('x')",
        "INSERT": "INSERT INTO t VALUES (2)",
        "CREATE": "CREATE TABLE evil (x)",
        "DROP": "DROP TABLE t",
        "UPDATE": "UPDATE t SET id = 3",
        "writable_schema": "PRAGMA writable_schema=ON",
        "VACUUM INTO a new file": f"VACUUM INTO '{tmp}/v.db'",
        "readfile": "SELECT readfile('/etc/passwd')",
        "write via CTE": "WITH x AS (SELECT 1) DELETE FROM t",
        "stacked statements": "SELECT 1; DROP TABLE t",
        "change journal mode": "PRAGMA journal_mode=DELETE",
    }


def test_duckdb_every_attack_is_refused_and_nothing_is_written(duck):
    conn, tmp = duck
    ran = []
    for name, sql in duck_attacks(tmp).items():
        try:
            conn.execute_query(sql)
            ran.append(name)
        except Exception:  # noqa: BLE001, S110 - refusal is the expected outcome
            pass
    assert not ran, f"DuckDB statements that ran: {ran}"
    assert sorted(p.name for p in tmp.iterdir()) == ["f.duckdb", "secret.csv"]
    assert len(conn.execute_query("SELECT * FROM t")) == 1  # data untouched, reads still work


def test_duckdb_engine_enforces_the_lock_even_if_the_keyword_filter_is_skipped(duck):
    """The regex is a courtesy; enable_external_access=false is the control."""
    conn, tmp = duck
    with pytest.raises(Exception):  # noqa: B017, PT011
        conn.connection.execute(f"SELECT * FROM read_csv('{tmp / 'secret.csv'}')").df()
    with pytest.raises(Exception):  # noqa: B017, PT011
        conn.connection.execute("SET enable_external_access=true")  # locked configuration


def test_sqlite_every_attack_is_refused_and_nothing_is_written(lite):
    conn, tmp, path = lite
    ran = []
    for name, sql in lite_attacks(tmp).items():
        try:
            conn.execute_query(sql)
            ran.append(name)
        except Exception:  # noqa: BLE001, S110
            pass
    assert not ran, f"SQLite statements that ran: {ran}"
    assert sorted(p.name for p in tmp.iterdir()) == ["f.sqlite"]
    check = sqlite3.connect(path)
    assert check.execute("SELECT count(*) FROM t").fetchone() == (1,)
    check.close()


def test_sqlite_engine_enforces_read_only_even_if_the_keyword_filter_is_skipped(lite):
    """mode=ro and the authorizer are the controls; the SELECT-only check is a courtesy."""
    conn, tmp, _ = lite
    with pytest.raises(sqlite3.Error):
        conn.connection.execute("CREATE TABLE evil (x)")
    with pytest.raises(sqlite3.Error):
        conn.connection.execute(f"ATTACH '{tmp}/y.db' AS y")
    with pytest.raises(sqlite3.Error):
        conn.connection.execute("INSERT INTO t VALUES (9)")


def test_duckdb_string_literal_with_a_keyword_is_not_a_false_positive(tmp_path):
    path = tmp_path / "n.duckdb"
    seed = duckdb.connect(str(path))
    seed.execute("CREATE TABLE sales (note VARCHAR)")
    seed.execute("INSERT INTO sales VALUES ('copy of report')")
    seed.close()
    conn = DuckDBConnector()
    conn.connect(str(path))
    try:
        assert len(conn.execute_query("SELECT * FROM sales WHERE note = 'copy of report'")) == 1
        # the literal stripping must not open a hole: the function call outside it is still caught
        with pytest.raises(ValueError):
            conn.execute_query("SELECT 'x', * FROM read_csv('/etc/passwd')")
    finally:
        conn.disconnect()


@pytest.mark.parametrize(
    "cls_path",
    ["app.connectors.postgresql.PostgreSQLConnector", "app.connectors.mysql.MySQLConnector"],
)
@pytest.mark.parametrize(
    ("conn", "secret"),
    [
        ("postgresql://alice:s3cr3t@db:5432/app", "s3cr3t"),
        ("mysql://alice:p@ss:word@db:3306/app", "p@ss:word"),
        ("postgresql://db/app?user=a&password=hunter2", "hunter2"),
    ],
)
def test_connection_string_password_never_appears_when_masked(cls_path, conn, secret):
    import importlib

    mod, name = cls_path.rsplit(".", 1)
    masked = getattr(importlib.import_module(mod), name)()._mask_credentials(conn)
    assert secret not in masked and "****" in masked
