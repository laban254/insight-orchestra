"""
Child-process entry point for the sandbox. Run as:

    python -I -B sandbox_worker.py <backend_dir>

The parent (SandboxExecutor) pipes a pickle `{"code", "df", "timeout"}` to stdin.
This process applies OS resource limits *before* any untrusted code runs, executes
the code under RestrictedPython, and writes ONE line of JSON to stdout. The parent
never unpickles anything this process produces, so a compromised worker cannot
reach back into the API server through the result channel.
"""

import json
import os
import pickle
import sys

MAX_MEMORY_BYTES = int(os.environ.get("SANDBOX_MAX_MEMORY_MB", "2048")) * 1024 * 1024
MAX_OPEN_FILES = 64
MAX_FILE_BYTES = 1024 * 1024  # generated code has no business writing files


def _apply_limits(timeout_s: int) -> None:
    try:
        import resource
    except ImportError:  # non-POSIX: parent's hard timeout is the only limit
        return
    for name, value in (
        ("RLIMIT_CPU", timeout_s + 2),
        ("RLIMIT_AS", MAX_MEMORY_BYTES),
        ("RLIMIT_NOFILE", MAX_OPEN_FILES),
        ("RLIMIT_FSIZE", MAX_FILE_BYTES),
        ("RLIMIT_CORE", 0),
    ):
        limit = getattr(resource, name, None)
        if limit is not None:
            try:
                resource.setrlimit(limit, (value, value))
            except (ValueError, OSError) as e:
                # Some platforms/containers refuse a particular limit. Keep going (the parent's
                # hard timeout still applies) but say so: a silently missing limit is a weaker sandbox.
                print(f"sandbox: could not apply {name}: {e}", file=sys.stderr)


def _encode(obj):
    """Encode a result as tagged, JSON-only data (no pickle)."""
    import numpy as np
    import pandas as pd

    if obj is None:
        return {"t": "none"}
    if isinstance(obj, pd.DataFrame):
        return {"t": "df", "v": obj.to_json(orient="split", date_format="iso")}
    if isinstance(obj, pd.Series):
        return {"t": "series", "v": obj.to_json(orient="split", date_format="iso")}
    if hasattr(obj, "to_json") and type(obj).__module__.startswith("plotly"):
        return {"t": "fig", "v": obj.to_json()}

    def default(o):
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, pd.DataFrame):
            return json.loads(o.to_json(orient="split", date_format="iso"))
        if isinstance(o, pd.Series):
            return json.loads(o.to_json(orient="split", date_format="iso"))
        if isinstance(o, set | frozenset):
            return sorted(o, key=str)
        return str(o)

    try:
        return {"t": "json", "v": json.loads(json.dumps(obj, default=default, allow_nan=False))}
    except (TypeError, ValueError):
        return {"t": "str", "v": str(obj)}


def main() -> int:
    backend_dir = sys.argv[1]
    payload = pickle.loads(sys.stdin.buffer.read())  # trusted: written by our own parent
    timeout_s = int(payload.get("timeout", 30))
    _apply_limits(timeout_s)

    sys.path.insert(0, backend_dir)
    from app.services.sandbox_executor import SandboxExecutor

    executor = SandboxExecutor(timeout_seconds=timeout_s)
    res = executor._execute_inprocess(payload["code"], payload.get("df"))
    try:
        encoded = _encode(res.result) if res.success else {"t": "none"}
    except Exception as e:  # noqa: BLE001 — never let encoding crash the protocol
        res.success, res.error = False, f"Could not serialise result: {e}"
        encoded = {"t": "none"}
    out = {
        "success": res.success,
        "output": res.output,
        "error": res.error,
        "result": encoded,
        "execution_time_ms": res.execution_time_ms,
    }
    sys.stdout.write("\n" + json.dumps(out))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
