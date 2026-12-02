"""
Tests for the sandbox hardening: import allowlist, blocked attribute routes,
process isolation, resource limits, and result round-tripping.
"""

import os
import subprocess
import sys

import pandas as pd
import pytest
from app.services import sandbox_executor
from app.services.sandbox_executor import SandboxExecutor


@pytest.fixture
def executor():
    return SandboxExecutor(timeout_seconds=15)


@pytest.fixture
def df():
    return pd.DataFrame(
        {
            "dept": ["a", "b", "a", "c"],
            "salary": [10.0, 20.0, 30.0, 40.0],
            "day": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]),
        }
    )


# --- import allowlist -------------------------------------------------------


@pytest.mark.parametrize(
    "stmt",
    [
        "import builtins",
        "import io",
        "import posix",
        "import ctypes",
        "import os",
        "import time",
        "import pickle",
        "from builtins import open",
        "from pandas.io import common",
        "from pandas import io",
        "import pandas.io.common",
        "import plotly.io",
        "from numpy import *",
        "from . import x",
    ],
)
def test_non_allowlisted_imports_are_refused(executor, df, stmt):
    res = executor.execute(f"{stmt}\nresult = 1", df)
    assert res.success is False
    assert "not allowed" in res.error or "Safety check failed" in res.error


@pytest.mark.parametrize(
    "stmt",
    [
        "import math",
        "import statistics",
        "from datetime import timedelta",
        "import numpy as np",
        "import plotly.express as px",
        "from collections import Counter",
    ],
)
def test_allowlisted_imports_work(executor, df, stmt):
    res = executor.execute(f"{stmt}\nresult = 1", df)
    assert res.success is True, res.error


# --- attribute routes back to files / processes ------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "result = pd.io.common.os",
        "result = px.io",
        "import numpy as np\nresult = np.load",
        "import numpy as np\nresult = np.ctypeslib",
        "result = df.style",
        "result = px.bar(df, x='dept', y='salary').write_html",
    ],
)
def test_escape_routes_via_allowed_libraries_are_blocked(executor, df, code):
    res = executor.execute(code, df)
    assert res.success is False


def test_runtime_import_guard_blocks_dynamic_imports(executor, df):
    # __import__ is not callable by name (blocked); string-built attribute access is too.
    assert executor.execute("result = __import__('os')", df).success is False


# --- process isolation --------------------------------------------------------


def test_infinite_loop_is_killed_not_leaked(df):
    ex = SandboxExecutor(timeout_seconds=2)
    res = ex.execute("while True:\n    pass", df)
    assert res.success is False
    assert "timed out" in res.error.lower()
    # and the executor is immediately usable again
    assert ex.execute("result = 1 + 1", df).result == 2


def test_child_environment_has_no_secrets(monkeypatch, executor):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("ADMIN_PASSWORD", "hunter2")
    env = executor._child_env()
    assert "OPENAI_API_KEY" not in env
    assert "ADMIN_PASSWORD" not in env
    assert all("secret" not in v and "hunter2" not in v for v in env.values())


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux /proc semantics")
@pytest.mark.skipif(
    os.environ.get("SANDBOX_HARDEN_PARENT") == "0", reason="parent hardening disabled"
)
def test_parent_environ_is_unreadable_to_children(monkeypatch):
    monkeypatch.setattr(sandbox_executor, "_parent_hardened", False)
    sandbox_executor._harden_parent_process()
    code = (
        "import os,sys\n"
        "try:\n"
        f"    open('/proc/{os.getpid()}/environ','rb').read(1)\n"
        "    print('READABLE')\n"
        "except PermissionError:\n"
        "    print('DENIED')\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=30
    ).stdout.strip()
    assert out == "DENIED"


def test_memory_limit_error_is_reported_cleanly(df):
    # A small budget on top of the already-loaded libraries: a big allocation must fail.
    ex = SandboxExecutor(timeout_seconds=15, memory_limit_mb=64)
    res = ex.execute("result = len([0] * 400_000_000)", df)
    assert res.success is False
    assert res.error


# --- results survive the process boundary --------------------------------------


def test_scalar_and_container_results(executor, df):
    assert executor.execute("result = float(df['salary'].mean())", df).result == 25.0
    assert executor.execute("result = int(len(df))", df).result == 4
    assert executor.execute("result = 'x'", df).result == "x"
    assert executor.execute("result = {'a': 1, 'b': [1, 2]}", df).result == {"a": 1, "b": [1, 2]}
    assert executor.execute("result = None", df).result is None
    assert executor.execute("result = bool(df['salary'].max() > 1)", df).result is True


def test_numpy_scalar_becomes_python_float(executor, df):
    res = executor.execute("result = df['salary'].mean()", df)
    assert isinstance(res.result, float)


def test_dataframe_round_trip_keeps_types(executor, df):
    res = executor.execute("result = df.sort_values('salary', ascending=False).head(2)", df)
    assert res.success, res.error
    out = res.result
    assert isinstance(out, pd.DataFrame)
    assert list(out.columns) == ["dept", "salary", "day"]
    assert pd.api.types.is_datetime64_any_dtype(out["day"])
    assert out["salary"].tolist() == [40.0, 30.0]


def test_series_round_trip_keeps_index_and_name(executor, df):
    res = executor.execute("result = df.groupby('dept')['salary'].mean()", df)
    assert res.success, res.error
    s = res.result
    assert isinstance(s, pd.Series)
    assert s.name == "salary"
    assert s.index.name == "dept"
    assert s.to_dict() == {"a": 20.0, "b": 20.0, "c": 40.0}


def test_plotly_figure_round_trip(executor, df):
    res = executor.execute("result = px.bar(df, x='dept', y='salary')", df)
    assert res.success, res.error
    assert hasattr(res.result, "to_plotly_json")
    assert "plotly" in type(res.result).__module__
    assert res.result.to_plotly_json()["data"][0]["type"] == "bar"


def test_stdout_is_captured_not_leaked(executor, df):
    res = executor.execute("print('hello')\nresult = 1", df)
    assert res.success and "hello" in res.output


def test_runtime_error_message_reaches_caller(executor, df):
    res = executor.execute("result = df['missing'].sum()", df)
    assert res.success is False
    assert "Execution error" in res.error
