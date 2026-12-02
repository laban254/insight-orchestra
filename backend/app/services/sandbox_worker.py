"""
Child-process entry point for SandboxExecutor.

Runs exactly one piece of generated code and writes a JSON result envelope.
Started as ``python -m app.services.sandbox_worker <workdir> <memory_mb> <timeout_s>``
with a scrubbed environment (see SandboxExecutor._child_env).

Trust model: the parent wrote ``input.pkl`` so the child may unpickle it; the
child's output is JSON only, and the parent never unpickles anything the child
produced.
"""

import json
import os
import pickle
import sys
import time
from typing import Any


def _current_vm_bytes() -> int:
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[0]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


def _limit_resources(memory_mb: int, timeout_s: int) -> None:
    """Apply CPU, file-size and address-space limits (POSIX). Called after the
    heavy imports so the memory budget covers what the user code allocates."""
    try:
        import resource
    except ImportError:  # not POSIX
        return
    try:
        cpu_budget = int(time.process_time()) + timeout_s + 1
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_budget, cpu_budget + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (10 * 1024 * 1024, 10 * 1024 * 1024))
        vm = _current_vm_bytes()
        if vm and memory_mb > 0:
            limit = vm + memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ValueError, OSError):
        pass


def _jsonable(obj: Any, depth: int = 0) -> Any:
    """Convert common result shapes to JSON-safe values (best effort)."""
    import numpy as np
    import pandas as pd

    if depth > 6:
        return str(obj)
    if obj is None or isinstance(obj, bool | int | float | str):
        return obj
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return [_jsonable(v, depth + 1) for v in obj.tolist()]
    if isinstance(obj, pd.Timestamp | pd.Timedelta):
        return str(obj)
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if isinstance(obj, pd.DataFrame):
        return json.loads(obj.to_json(orient="records", date_format="iso"))
    if isinstance(obj, pd.Series):
        return json.loads(obj.to_json(orient="split", date_format="iso"))
    if isinstance(obj, dict):
        return {str(k): _jsonable(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list | tuple | set | frozenset):
        return [_jsonable(v, depth + 1) for v in obj]
    return str(obj)


def encode_result(result: Any) -> dict[str, Any] | None:
    """Wrap a result in a {"kind", "value"} envelope the parent can rebuild."""
    import pandas as pd

    if result is None:
        return None
    module = (type(result).__module__ or "").lower()
    if hasattr(result, "to_plotly_json") and "plotly" in module:
        return {"kind": "plotly", "value": result.to_json()}
    try:
        if isinstance(result, pd.DataFrame):
            return {"kind": "dataframe", "value": result.to_json(orient="table", date_format="iso")}
        if isinstance(result, pd.Series):
            name = result.name
            frame = result.to_frame(name="value" if name is None else name)
            return {
                "kind": "series",
                "name": None if name is None else str(name),
                "value": frame.to_json(orient="table", date_format="iso"),
            }
    except Exception:
        return {"kind": "value", "value": str(result)}
    return {"kind": "value", "value": _jsonable(result)}


def main(argv: list[str]) -> int:
    workdir, memory_mb, timeout_s = argv[1], int(argv[2]), int(argv[3])

    with open(os.path.join(workdir, "input.pkl"), "rb") as f:
        payload = pickle.load(f)

    # Import everything the code may touch *before* applying limits.
    import numpy  # noqa: F401
    import pandas  # noqa: F401
    import plotly.express  # noqa: F401
    import plotly.io  # noqa: F401

    from app.services.sandbox_executor import SandboxExecutor

    _limit_resources(memory_mb, timeout_s)

    executor = SandboxExecutor(timeout_seconds=timeout_s)
    res = executor._execute_in_process(
        payload["code"], payload.get("df"), **payload.get("kwargs", {})
    )

    out: dict[str, Any] = {
        "success": res.success,
        "output": res.output,
        "error": res.error,
        "result": None,
    }
    if res.success:
        try:
            out["result"] = encode_result(res.result)
        except Exception as e:  # result could not be serialized
            out["success"] = False
            out["error"] = f"Execution error: could not return the result ({e})"

    tmp = os.path.join(workdir, "output.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f)
    os.replace(tmp, os.path.join(workdir, "output.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
