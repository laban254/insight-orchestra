"""
Sandbox Executor - run LLM-generated pandas/plotly code with defense in depth.

Layers (none of them alone is a security boundary):

1. Static checks on the syntax tree: an import *allowlist*, blocked attribute
   names (file/process/network helpers and the escape-hatch modules reachable
   from pandas/numpy/plotly), blocked builtins, no dunder access.
2. RestrictedPython compilation and a restricted builtins table.
3. Process isolation: the code runs in a short-lived child process with a
   scrubbed environment (no API keys), a CPU limit, an address-space limit,
   a file-size limit, and a wall-clock timeout that kills the whole process
   group. A runaway or malicious snippet can no longer wedge the API server,
   and the child never unpickles anything: results come back as JSON only.

Not covered: network access from the child is not blocked (the backend needs
egress for LLM calls). For untrusted multi-user deployments, also run the
backend container with a restrictive egress policy and as a non-root user.
"""

import ast
import ctypes
import io
import json
import logging
import os
import pickle
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from RestrictedPython import compile_restricted
from RestrictedPython.PrintCollector import PrintCollector

logger = logging.getLogger(__name__)

# Child results are small JSON documents; refuse anything absurd.
MAX_OUTPUT_BYTES = 50 * 1024 * 1024
DEFAULT_MEMORY_LIMIT_MB = 2048


@dataclass
class ExecutionResult:
    """Result of sandboxed code execution."""

    success: bool
    output: str = ""
    error: str = ""
    result: Any = None
    execution_time_ms: float = 0.0
    memory_used_mb: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "output": self.output,
            "error": self.error,
            "result": self.result,
            "execution_time_ms": self.execution_time_ms,
            "memory_used_mb": self.memory_used_mb,
        }


class SandboxExecutor:
    """Executes generated code in an isolated child process (see module docstring)."""

    # Imports generated code may use. Everything else is refused, including
    # stdlib modules that give file, process or interpreter access (builtins,
    # io, posix, ctypes, ...), which a denylist inevitably misses.
    ALLOWED_IMPORT_ROOTS = {
        "pandas",
        "numpy",
        "plotly",
        "scipy",
        "statsmodels",
        "math",
        "statistics",
        "datetime",
        "calendar",
        "re",
        "json",
        "collections",
        "itertools",
        "functools",
        "operator",
        "typing",
        "decimal",
        "fractions",
        "numbers",
        "string",
        "textwrap",
        "bisect",
        "heapq",
        "random",
    }

    # Attribute names refused anywhere in the code. These are the routes from the
    # allowed libraries back to files, processes and the interpreter
    # (e.g. pandas.io.common.os, numpy.ctypeslib, plotly figure writers).
    BLOCKED_ATTRIBUTES = {
        "io",
        "os",
        "sys",
        "subprocess",
        "builtins",
        "posix",
        "nt",
        "compat",
        "testing",
        "util",
        "ctypeslib",
        "f2py",
        "distutils",
        "load",
        "loads",
        "loadtxt",
        "genfromtxt",
        "fromfile",
        "fromregex",
        "memmap",
        "DataSource",
        "save",
        "savez",
        "savez_compressed",
        "savetxt",
        "tofile",
        "system",
        "popen",
        "import_module",
        "write_html",
        "write_image",
        "write_images",
        "write_json",
        "show",
        "style",
    }

    BLOCKED_MODULES = {
        "os",
        "sys",
        "subprocess",
        "socket",
        "requests",
        "urllib",
        "shutil",
        "pathlib",
        "tempfile",
        "glob",
        "fnmatch",
        "pickle",
        "shelve",
        "marshal",
        "ctypes",
        "cffi",
        "importlib",
        "imp",
        "runpy",
        "code",
        "codeop",
        "pty",
        "tty",
        "termios",
        "fcntl",
        "signal",
        "multiprocessing",
        "threading",
        "concurrent",
        "asyncio",
        "selectors",
        "ssl",
    }

    BLOCKED_CALLS = {"eval", "exec", "compile", "open", "breakpoint", "__import__"}

    # pandas I/O and eval-alike methods — blocked regardless of receiver
    # (df.eval(), pd.read_pickle(), a chained df.x.to_sql(), etc.), since
    # generated code only ever needs to transform the pre-loaded `df`; it
    # never legitimately reads/writes files, hits a DB, or runs a second
    # eval. This is defense-in-depth alongside the AST checks below, not a
    # substitute for process-level isolation — a hand-maintained blocklist
    # can't be exhaustive against a library as large as pandas.
    BLOCKED_METHOD_NAMES = {
        "get_rdataset",  # statsmodels: downloads from the network
        "get_data",
        "load_dataset",
        "datasets",
        "iolib",
        "vformat",  # string.Formatter: same attribute-walking as str.format
        "get_field",
        "eval",
        "query",
        "read_pickle",
        "read_hdf",
        "read_sql",
        "read_sql_query",
        "read_sql_table",
        "read_gbq",
        "read_html",
        "read_csv",
        "read_excel",
        "read_json",
        "read_parquet",
        "read_feather",
        "read_stata",
        "read_orc",
        "read_sas",
        "read_spss",
        "read_clipboard",
        "read_fwf",
        "read_xml",
        "to_pickle",
        "to_hdf",
        "to_sql",
        "to_gbq",
        "to_csv",
        "to_excel",
        "to_parquet",
        "to_feather",
        "to_stata",
        "to_orc",
        "to_xml",
        "to_html",
        "to_latex",
        "to_markdown",
        "to_clipboard",
        "to_json",
        "to_string",
    }

    BLOCKED_DUNDERS = {
        "__globals__",
        "__code__",
        "__builtins__",
        "__import__",
        "__subclasses__",
        "__mro__",
        "__bases__",
        "__loader__",
        "__spec__",
        "__reduce__",
        "__reduce_ex__",
    }

    SAFE_BUILTINS = {
        "abs": abs,
        "all": all,
        "any": any,
        "bin": bin,
        "bool": bool,
        "bytes": bytes,
        "callable": callable,
        "chr": chr,
        "complex": complex,
        "dict": dict,
        "divmod": divmod,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "format": format,
        "frozenset": frozenset,
        "hasattr": hasattr,
        "hash": hash,
        "hex": hex,
        "int": int,
        "isinstance": isinstance,
        "issubclass": issubclass,
        "iter": iter,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "next": next,
        "oct": oct,
        "ord": ord,
        "pow": pow,
        "print": print,
        "range": range,
        "repr": repr,
        "reversed": reversed,
        "round": round,
        "set": set,
        "slice": slice,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
    }

    def __init__(
        self,
        timeout_seconds: int = 30,
        memory_limit_mb: int | None = None,
    ):
        self.timeout_seconds = timeout_seconds
        if memory_limit_mb is None:
            try:
                memory_limit_mb = int(
                    os.environ.get("SANDBOX_MEMORY_LIMIT_MB", DEFAULT_MEMORY_LIMIT_MB)
                )
            except ValueError:
                memory_limit_mb = DEFAULT_MEMORY_LIMIT_MB
        self.memory_limit_mb = memory_limit_mb
        _harden_parent_process()

    # ------------------------------------------------------------------ checks

    @classmethod
    def _import_allowed(cls, dotted: str) -> bool:
        parts = dotted.split(".")
        if parts[0] not in cls.ALLOWED_IMPORT_ROOTS:
            return False
        return not any(p in cls.BLOCKED_ATTRIBUTES or p.startswith("_") for p in parts)

    @staticmethod
    def _template_is_plain(template: str, depth: int = 0) -> bool:
        """True if every replacement field is a bare name or position (no `.attr` / `[key]`)."""
        import string

        if depth > 3:
            return False
        try:
            fields = list(string.Formatter().parse(template))
        except ValueError:
            return False
        for _, field_name, spec, _ in fields:
            if field_name is not None and not re.fullmatch(r"\w*", field_name):
                return False
            if spec and not SandboxExecutor._template_is_plain(spec, depth + 1):
                return False
        return True

    @classmethod
    def _format_call_is_safe(cls, func: ast.Attribute) -> tuple[bool, str]:
        """`"{0.__class__.__init__.__globals__}".format(df)` walks attributes without ever
        writing an attribute in the code, so the attribute checks never see it. Allow
        `.format` only on a literal template whose fields are plain names or positions."""
        target = func.value
        if not (isinstance(target, ast.Constant) and isinstance(target.value, str)):
            return False, f"Call to '.{func.attr}(...)' on a non-literal template is not allowed"
        if not cls._template_is_plain(target.value):
            return False, "Format fields with attribute or index access are not allowed"
        return True, ""

    def _check_safety(self, code: str) -> tuple[bool, str]:
        """
        AST-based safety analysis — not bypassable via string obfuscation.
        """
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return False, f"Syntax error: {e}"

        for node in ast.walk(tree):
            # Imports: allowlist only
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if not self._import_allowed(alias.name):
                        return False, f"Import of '{alias.name.split('.')[0]}' is not allowed"
            if isinstance(node, ast.ImportFrom):
                if node.level or not node.module or not self._import_allowed(node.module):
                    root = (node.module or "relative").split(".")[0]
                    return False, f"Import from '{root}' is not allowed"
                for alias in node.names:
                    if (
                        alias.name == "*"
                        or alias.name in self.BLOCKED_ATTRIBUTES
                        or alias.name.startswith("_")
                    ):
                        return False, f"Import of '{alias.name}' is not allowed"

            # Block calls to dangerous builtins
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id in self.BLOCKED_CALLS:
                    return False, f"Call to '{func.id}' is not allowed"
                if isinstance(func, ast.Attribute) and func.attr in ("format", "format_map"):
                    ok, reason = self._format_call_is_safe(func)
                    if not ok:
                        return False, reason

            # Block access to dangerous attributes
            if isinstance(node, ast.Attribute):
                if node.attr in self.BLOCKED_DUNDERS or node.attr.startswith("__"):
                    return False, f"Access to '{node.attr}' is not allowed"
                if node.attr in self.BLOCKED_METHOD_NAMES or node.attr.startswith("read_"):
                    # every pandas `read_*` reader touches files or the network; a prefix rule
                    # survives new readers (read_table was missed by the name list)
                    return False, f"Call to '.{node.attr}(...)' is not allowed"
                if node.attr in self.BLOCKED_ATTRIBUTES:
                    return False, f"Access to '.{node.attr}' is not allowed"

            # Block Name access to dangerous builtins not in safe set
            if isinstance(node, ast.Name) and node.id in self.BLOCKED_CALLS:
                if not isinstance(node.ctx, ast.Store):
                    return False, f"Reference to '{node.id}' is not allowed"

        return True, ""

    def _create_globals(self, df=None, **additional_globals) -> dict[str, Any]:
        """Create restricted globals dictionary."""
        try:
            from RestrictedPython.Guards import (  # type: ignore[attr-defined]
                guarded_iter_unpack_sequence,
                safe_iter,
                safer_getattr,
            )
        except Exception:
            # RestrictedPython releases differ in which guards they export.

            def safe_iter(obj):  # type: ignore[misc]
                return iter(obj)

            def guarded_iter_unpack_sequence(seq, count=None):  # type: ignore[misc]
                return seq

            def safer_getattr(obj, name, *args):  # type: ignore[misc]
                # Block underscore-prefixed names: the route to __class__ / __globals__.
                if not isinstance(name, str):
                    raise TypeError("attribute name must be a string")
                if name.startswith("_"):
                    raise AttributeError(f"access to '{name}' is not allowed")
                return getattr(obj, name, *args)

        safe_builtins = dict(self.SAFE_BUILTINS)
        cls = type(self)

        def _guarded_import(name, _globals=None, _locals=None, fromlist=(), level=0):
            names = [name, *[f"{name}.{f}" for f in (fromlist or ()) if f != "*"]]
            if level or not all(cls._import_allowed(n) for n in names):
                raise ImportError(f"import of '{name.split('.')[0]}' is not allowed")
            return __import__(name, _globals, _locals, fromlist, level)

        safe_builtins["__import__"] = _guarded_import

        globals_dict: dict[str, Any] = {
            # RestrictedPython rewrites print() to use a collector; a bare print here made
            # every generated print() fail with "'NoneType' ... '_call_print'".
            "_print_": PrintCollector,
            "_getattr_": safer_getattr,
            "_iter_": safe_iter,
            "_iter_unpack_sequence_": guarded_iter_unpack_sequence,
            "_next_": next,
            "_setitem_": lambda obj, index, value: obj.__setitem__(index, value),
            "_getitem_": lambda obj, index: obj.__getitem__(index),
            "_getiter_": safe_iter,
            "_globals_": {},
            # "__builtins__" is the key exec actually reads.
            "__builtins__": safe_builtins,
        }

        try:
            import pandas as pd
            import plotly.express as px

            globals_dict["pd"] = pd
            globals_dict["px"] = px
        except ImportError:
            logger.warning("pandas/plotly not available in sandbox")

        if df is not None:
            globals_dict["df"] = df
            globals_dict["result"] = None

        globals_dict.update(additional_globals)
        return globals_dict

    # --------------------------------------------------------------- execution

    def _execute_in_process(self, code: str, df=None, **kwargs) -> ExecutionResult:
        """Run `code` in THIS process. Only called inside the isolated child
        (see sandbox_worker.py); everything else goes through execute()."""
        start_time = time.time()
        is_safe, error_msg = self._check_safety(code)
        if not is_safe:
            return ExecutionResult(
                success=False,
                error=f"Safety check failed: {error_msg}",
                execution_time_ms=(time.time() - start_time) * 1000,
            )
        try:
            byte_code = compile_restricted(code, filename="<inline>", mode="exec")
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=f"Compilation error: {str(e)}",
                execution_time_ms=(time.time() - start_time) * 1000,
            )

        globals_dict = self._create_globals(df, **kwargs)
        stdout_capture = io.StringIO()
        stderr_capture = io.StringIO()
        try:
            with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
                exec(byte_code, globals_dict)
            collector = globals_dict.get("_print")
            printed = "".join(getattr(collector, "txt", []) or [])
            return ExecutionResult(
                success=True,
                output=stdout_capture.getvalue() + printed,
                error=stderr_capture.getvalue(),
                result=globals_dict.get("result", None),
                execution_time_ms=(time.time() - start_time) * 1000,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=f"Execution error: {str(e)}",
                execution_time_ms=(time.time() - start_time) * 1000,
            )

    def _child_env(self) -> dict[str, str]:
        """Minimal environment for the child: nothing from the parent's
        environment (API keys, DB URLs, tokens) is passed on."""
        backend_dir = str(Path(__file__).resolve().parents[2])
        workdir_env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "PYTHONPATH": backend_dir,
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "LANG": "C.UTF-8",
        }
        return workdir_env

    def execute(self, code: str, df=None, **kwargs) -> ExecutionResult:
        """Check the code, then run it in an isolated, resource-limited child process."""
        start_time = time.time()

        is_safe, error_msg = self._check_safety(code)
        if not is_safe:
            return ExecutionResult(
                success=False,
                error=f"Safety check failed: {error_msg}",
                execution_time_ms=(time.time() - start_time) * 1000,
            )
        try:
            compile_restricted(code, filename="<inline>", mode="exec")
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=f"Compilation error: {str(e)}",
                execution_time_ms=(time.time() - start_time) * 1000,
            )

        workdir = tempfile.mkdtemp(prefix="io-sandbox-")
        try:
            with open(os.path.join(workdir, "input.pkl"), "wb") as f:
                # The child is trusted to read this (we wrote it); we never read pickle back.
                pickle.dump(
                    {"code": code, "df": df, "kwargs": kwargs}, f, protocol=pickle.HIGHEST_PROTOCOL
                )

            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "app.services.sandbox_worker",
                    workdir,
                    str(self.memory_limit_mb),
                    str(self.timeout_seconds),
                ],
                cwd=workdir,
                env=self._child_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            try:
                _, stderr = proc.communicate(timeout=self.timeout_seconds)
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                proc.communicate()
                return ExecutionResult(
                    success=False,
                    error=f"Execution timed out after {self.timeout_seconds}s",
                    execution_time_ms=(time.time() - start_time) * 1000,
                )

            out_path = os.path.join(workdir, "output.json")
            if not os.path.exists(out_path):
                tail = (stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:]
                reason = _describe_exit(proc.returncode)
                return ExecutionResult(
                    success=False,
                    error=f"Execution error: {reason}" + (f" ({tail[0]})" if tail else ""),
                    execution_time_ms=(time.time() - start_time) * 1000,
                )
            if os.path.getsize(out_path) > MAX_OUTPUT_BYTES:
                return ExecutionResult(
                    success=False,
                    error="Execution error: result is too large to return",
                    execution_time_ms=(time.time() - start_time) * 1000,
                )
            with open(out_path, encoding="utf-8") as f:
                data = json.load(f)
            return ExecutionResult(
                success=bool(data.get("success")),
                output=data.get("output", ""),
                error=data.get("error", ""),
                result=decode_result(data.get("result")),
                execution_time_ms=(time.time() - start_time) * 1000,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=f"Execution error: {str(e)}",
                execution_time_ms=(time.time() - start_time) * 1000,
            )
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def execute_with_retry(
        self, code: str, df=None, max_retries: int = 2, **kwargs
    ) -> ExecutionResult:
        """Execute code, retrying on failure up to `max_retries` extra times."""
        last_result: ExecutionResult | None = None
        for attempt in range(max_retries + 1):
            last_result = self.execute(code, df, **kwargs)
            if last_result.success:
                logger.info(f"Code executed successfully on attempt {attempt + 1}")
                return last_result
            logger.warning(f"Execution failed (attempt {attempt + 1}): {last_result.error}")

        logger.error(f"Code failed after {max_retries + 1} attempts")
        # The loop always runs at least once, so last_result is set here.
        assert last_result is not None
        return last_result


# ------------------------------------------------------------------ helpers


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()


def _describe_exit(returncode: int | None) -> str:
    if returncode is None:
        return "sandbox process did not finish"
    if returncode < 0:
        try:
            name = signal.Signals(-returncode).name
        except ValueError:
            name = f"signal {-returncode}"
        if name == "SIGXCPU":
            return "CPU time limit exceeded"
        return f"sandbox process was terminated ({name}); possibly out of memory"
    return f"sandbox process exited with code {returncode}"


_parent_hardened = False


def _harden_parent_process() -> None:
    """Mark this process non-dumpable (Linux). That makes /proc/<pid>/environ and
    /proc/<pid>/mem of the API server unreadable to its own child processes
    (the child is dumpable again after exec), so generated code that somehow
    got a file read still cannot lift API keys from the parent's environment.
    Best effort; set SANDBOX_HARDEN_PARENT=0 to disable."""
    global _parent_hardened
    if _parent_hardened or os.environ.get("SANDBOX_HARDEN_PARENT") == "0":
        return
    _parent_hardened = True
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE = 4
        except Exception:  # pragma: no cover - best effort
            logger.debug("could not set PR_SET_DUMPABLE")


def decode_result(enc: dict | None) -> Any:
    """Rebuild a Python object from the JSON envelope the worker wrote."""
    if not enc:
        return None
    kind = enc.get("kind")
    value = enc.get("value")
    if kind == "plotly":
        import plotly.io as pio

        return pio.from_json(value)
    if kind in ("dataframe", "series"):
        import pandas as pd

        frame = pd.read_json(io.StringIO(value), orient="table")
        if kind == "dataframe":
            return frame
        series = frame.iloc[:, 0]
        series.name = enc.get("name")
        return series
    return value
