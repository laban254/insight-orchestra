"""
Unit tests for Sandbox Executor.
"""

import pandas as pd
import pytest
from app.services.sandbox_executor import SandboxExecutor


class TestSandboxExecutor:
    """Test cases for SandboxExecutor."""

    @pytest.fixture
    def executor(self):
        """Create a SandboxExecutor instance."""
        return SandboxExecutor(timeout_seconds=10)

    def test_execute_simple_calculation(self, executor, sample_dataframe):
        """Test executing simple pandas calculations."""
        code = """
result = df['age'].mean()
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is True
        assert result.error == ""
        assert isinstance(result.result, float)

    def test_execute_groupby(self, executor, sample_dataframe):
        """Test executing groupby operations."""
        code = """
result = df.groupby('department')['salary'].mean()
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is True
        assert result.error == ""
        assert hasattr(result.result, "__iter__")

    def test_execute_with_conditionals(self, executor, sample_dataframe):
        """Test executing code with conditionals."""
        code = """
avg_age = df['age'].mean()
if avg_age > 25:
    result = "Above 25"
else:
    result = "25 or below"
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is True
        assert result.result == "Above 25"

    def test_blocked_import_os(self, executor, sample_dataframe):
        """Test that os import is blocked."""
        code = """
import os
result = os.getcwd()
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert "Safety check failed" in result.error or "Blocked pattern" in result.error

    def test_blocked_import_subprocess(self, executor, sample_dataframe):
        """Test that subprocess import is blocked."""
        code = """
import subprocess
result = subprocess.run(['ls'], capture_output=True)
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert result.error and not result.success

    def test_blocked_eval(self, executor, sample_dataframe):
        """Test that eval is blocked."""
        code = """
result = eval("1 + 1")
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert result.error and not result.success

    def test_blocked_exec(self, executor, sample_dataframe):
        """Test that exec is blocked."""
        code = """
exec("print('hello')")
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert result.error and not result.success

    def test_blocked_file_operations(self, executor, sample_dataframe):
        """Test that file operations are blocked."""
        code = """
with open('test.txt', 'w') as f:
    f.write('hello')
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert result.error and not result.success

    def test_execution_timeout(self):
        """Test that long-running code times out."""
        executor = SandboxExecutor(timeout_seconds=1)
        code = """
while True:
    pass
result = 1
"""
        result = executor.execute(code, pd.DataFrame({"a": [1, 2, 3]}))

        assert result.success is False
        assert "timed out" in result.error.lower()

    def test_execution_with_syntax_error(self, executor, sample_dataframe):
        """Test that syntax errors are caught at compile time."""
        code = """
result = df['age].mean()  # Missing quote
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert "Syntax error" in result.error or "syntax" in result.error.lower()

    def test_execution_with_runtime_error(self, executor, sample_dataframe):
        """Test that runtime errors are caught."""
        code = """
result = df['nonexistent_column'].sum()
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is False
        assert "Execution error" in result.error

    def test_execution_result_to_dict(self, executor, sample_dataframe):
        """Test ExecutionResult serialization."""
        code = """
result = df['age'].mean()
"""
        result = executor.execute(code, sample_dataframe)
        result_dict = result.to_dict()

        assert "success" in result_dict
        assert "output" in result_dict
        assert "error" in result_dict
        assert "result" in result_dict
        assert "execution_time_ms" in result_dict

    def test_execute_with_retry_success(self, executor, sample_dataframe):
        """Test retry mechanism with eventual success."""
        code = """
result = df['age'].mean()
"""
        result = executor.execute_with_retry(code, sample_dataframe, max_retries=2)

        assert result.success is True

    def test_safe_builtins_available(self, executor, sample_dataframe):
        """Test that safe builtins are available."""
        code = """
result = len(df)
avg = sum(df['age']) / len(df['age'])
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is True

    def test_plotly_available(self, executor, sample_dataframe):
        """Test that plotly is available."""
        code = """
import plotly.express as px
fig = px.bar(df, x='department', y='salary')
result = fig is not None
"""
        result = executor.execute(code, sample_dataframe)

        assert result.success is True
        assert result.result is True

    def test_getattr_dunder_escape_blocked(self, executor, sample_dataframe):
        """A dunder name built from string pieces must not reach __class__."""
        code = "result = getattr(df, '__cla' + 'ss__')"
        result = executor.execute(code, sample_dataframe)
        assert result.success is False

    def test_subclasses_walk_blocked(self, executor, sample_dataframe):
        """The classic type/object __subclasses__ escape must be blocked."""
        code = "result = ().__class__.__bases__[0].__subclasses__()"
        result = executor.execute(code, sample_dataframe)
        assert result.success is False

    def test_type_and_object_not_exposed(self, executor, sample_dataframe):
        """type() / object() are no longer handed to generated code."""
        assert executor.execute("result = type(df)", sample_dataframe).success is False
        assert executor.execute("result = object()", sample_dataframe).success is False

    def test_literal_dunder_attribute_access_blocked(self, executor, sample_dataframe):
        """Direct dot syntax (not just getattr()) must go through the same
        guard — RestrictedPython's compiler refuses it outright."""
        result = executor.execute("result = df.__class__", sample_dataframe)
        assert result.success is False

    def test_traceback_frame_escape_blocked(self, executor, sample_dataframe):
        """A classic sandbox escape: walk an exception's __traceback__ to
        reach a live frame's globals (and from there, real builtins)."""
        code = "try:\n    1 / 0\nexcept Exception as e:\n    result = e.__traceback__"
        result = executor.execute(code, sample_dataframe)
        assert result.success is False

    def test_globals_and_vars_builtins_not_available(self, executor, sample_dataframe):
        """globals()/vars() aren't on the allowlist, so they're simply
        undefined rather than sandboxed — confirm they fail closed."""
        assert executor.execute("result = globals()", sample_dataframe).success is False
        assert executor.execute("result = vars()", sample_dataframe).success is False

    def test_builtins_dict_does_not_leak_the_real_import(self, executor, sample_dataframe):
        """`__builtins__` itself is refused as a variable name at compile
        time, closing off the "grab the guarded __import__ out of the
        restricted builtins dict" route."""
        code = "result = __builtins__['__import__']('os')"
        result = executor.execute(code, sample_dataframe)
        assert result.success is False

    def test_attribute_assignment_is_blocked(self, executor, sample_dataframe):
        """No `_write_` guard is configured, so any `obj.attr = value`
        fails closed rather than silently allowing mutation."""
        result = executor.execute("df.__class__ = int\nresult = 1", sample_dataframe)
        assert result.success is False

    def test_setattr_builtin_not_available(self, executor, sample_dataframe):
        result = executor.execute("result = setattr(df, 'x', 1)", sample_dataframe)
        assert result.success is False

    def test_execute_with_retry_stops_at_limit(self, sample_dataframe):
        """A persistently failing query runs exactly max_retries + 1 times."""
        executor = SandboxExecutor(timeout_seconds=5)
        calls = {"n": 0}
        real_execute = executor.execute

        def counting_execute(code, df=None, **kwargs):
            calls["n"] += 1
            return real_execute(code, df, **kwargs)

        executor.execute = counting_execute  # type: ignore[method-assign]
        result = executor.execute_with_retry(
            "result = df['does_not_exist'].sum()", sample_dataframe, max_retries=2
        )
        assert result.success is False
        assert calls["n"] == 3


class TestSandboxIsolation:
    """The process-isolation and allowlist guarantees."""

    @pytest.fixture
    def executor(self):
        return SandboxExecutor(timeout_seconds=10)

    @pytest.mark.parametrize("mod", ["posix", "io", "builtins", "gc", "inspect", "time", "types"])
    def test_modules_outside_the_allowlist_are_rejected(self, executor, sample_dataframe, mod):
        result = executor.execute(f"import {mod}\nresult = 1", sample_dataframe)
        assert result.success is False
        assert "not allowed" in result.error

    def test_relative_import_rejected(self, executor, sample_dataframe):
        assert executor.execute("from . import x\nresult = 1", sample_dataframe).success is False

    def test_numpy_file_io_blocked(self, executor, sample_dataframe):
        code = "import numpy as np\nresult = np.loadtxt('/etc/passwd', dtype=str)"
        assert executor.execute(code, sample_dataframe).success is False

    def test_runs_in_a_separate_process_without_secrets(self, monkeypatch, sample_dataframe):
        """Worker env is scrubbed: API keys in the server env never reach generated code."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
        from app.services import sandbox_executor as mod

        seen = {}
        real_run = mod.subprocess.run

        def spy(*a, **kw):
            seen["env"] = kw["env"]
            seen["argv"] = a[0]
            return real_run(*a, **kw)

        monkeypatch.setattr(mod.subprocess, "run", spy)
        result = SandboxExecutor(timeout_seconds=10).execute("result = len(df)", sample_dataframe)
        assert result.success and result.result == 4
        assert "OPENAI_API_KEY" not in seen["env"]
        assert "-I" in seen["argv"]

    def test_cpu_bound_loop_is_killed(self):
        import time

        t0 = time.time()
        result = SandboxExecutor(timeout_seconds=1).execute("while True:\n    pass", None)
        assert result.success is False and "timed out" in result.error.lower()
        assert time.time() - t0 < 8

    def test_memory_bomb_is_contained(self, monkeypatch, sample_dataframe):
        monkeypatch.setenv("SANDBOX_MAX_MEMORY_MB", "1024")
        code = "x = [0] * (10 ** 10)\nresult = len(x)"
        result = SandboxExecutor(timeout_seconds=10).execute(code, sample_dataframe)
        assert result.success is False

    def test_result_types_round_trip(self, executor, sample_dataframe):
        r = executor.execute(
            "result = df.groupby('department')['salary'].mean().reset_index()", sample_dataframe
        )
        assert r.success and list(r.result.columns) == ["department", "salary"]
        r = executor.execute("result = df['salary'].describe()", sample_dataframe)
        assert r.success and float(r.result["max"]) == 85000
        r = executor.execute(
            "result = {'n': len(df), 'avg': float(df['age'].mean())}", sample_dataframe
        )
        assert r.success and r.result["n"] == 4
        r = executor.execute(
            "import plotly.express as px\nresult = px.bar(df, x='name', y='age')", sample_dataframe
        )
        assert r.success and r.result.data[0].type == "bar"
