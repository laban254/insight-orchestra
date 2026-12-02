"""Turning agent output into a comparable form, deciding correctness, and classifying failures.

Correctness rule (also documented in docs/evals/README.md)
---------------------------------------------------------
A result is first *canonicalised* to one of:
  scalar   one number or one string          (bools count as numbers)
  mapping  label -> scalar                   (a Series, a 2-column table, a dict)
  table    list of rows                      (anything else tabular)
  list     ordered list of scalars
and then compared with the reference:
  * numbers match within max(0.01, 0.01% of the expected value)
  * strings match case-insensitively after trimming
  * mappings match when the label sets are equal (case-insensitive) and every value matches
  * tables match as an unordered set of rows
A wrong answer that still matches under the *loose* rules below is a formatting
failure, not a logic failure:
  * a number equal to the expected value after rounding to 0, 1 or 2 decimals, or equal
    after x100 or /100 (percent vs fraction). There is no percentage tolerance: 249.75 vs
    249.05 is a wrong answer, not a formatting slip
  * a mapping whose values match as a multiset (labels differ)
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

ABS_TOL = 0.01
REL_TOL = 1e-4

# Failure taxonomy. `other` always carries the raw error so nothing is hidden.
HALLUCINATED = "hallucinated_column_or_table"
WRONG_AGG = "wrong_aggregation_or_grouping"
WRONG_FILTER = "wrong_filter"
BLOCKED_IMPORT = "blocked_or_unsafe_import"
TIMEOUT = "sandbox_timeout"
RUNTIME = "runtime_error"
FORMATTING = "correct_code_wrong_formatting"
REFUSED = "refused_or_no_answer"
PROVIDER = "provider_error"
OTHER = "other"

TAXONOMY = [
    HALLUCINATED,
    WRONG_AGG,
    WRONG_FILTER,
    BLOCKED_IMPORT,
    TIMEOUT,
    RUNTIME,
    FORMATTING,
    REFUSED,
    PROVIDER,
    OTHER,
]


# ---------------------------------------------------------------- canonical form


def _is_number(x: Any) -> bool:
    return isinstance(x, bool | int | float | np.number | np.bool_) and not (
        isinstance(x, float) and math.isnan(x)
    )


def _scalar(x: Any) -> Any:
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, bool):
        return float(x)
    if isinstance(x, int | float):
        return float(x)
    if isinstance(x, pd.Timestamp):
        return x.isoformat()
    return str(x).strip()


def canonicalize(obj: Any) -> dict[str, Any]:
    """Map a result object to {"kind": ..., "value": ...}. Never raises."""
    try:
        return _canonicalize(obj)
    except Exception:  # an unusual object must not crash the run
        return {"kind": "other", "value": str(obj)[:200]}


def _canonicalize(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {"kind": "none", "value": None}
    if _is_number(obj) or isinstance(obj, str | pd.Timestamp):
        return {"kind": "scalar", "value": _scalar(obj)}
    if isinstance(obj, pd.Series):
        if len(obj) == 1:
            return {"kind": "scalar", "value": _scalar(obj.iloc[0])}
        return {"kind": "mapping", "value": {str(k): _scalar(v) for k, v in obj.items()}}
    if isinstance(obj, pd.DataFrame):
        return _canonicalize_frame(obj)
    if isinstance(obj, dict):
        if all(not isinstance(v, dict | list | tuple) for v in obj.values()):
            return {"kind": "mapping", "value": {str(k): _scalar(v) for k, v in obj.items()}}
        return {"kind": "other", "value": str(obj)[:200]}
    if isinstance(obj, list | tuple | set | np.ndarray):
        items = list(obj)
        if len(items) == 1 and not isinstance(items[0], list | tuple | dict):
            return {"kind": "scalar", "value": _scalar(items[0])}
        if all(not isinstance(i, list | tuple | dict) for i in items):
            return {"kind": "list", "value": [_scalar(i) for i in items]}
        return {"kind": "other", "value": str(items)[:200]}
    if hasattr(obj, "to_plotly_json"):
        return {"kind": "other", "value": "plotly figure"}
    return {"kind": "other", "value": str(obj)[:200]}


def _canonicalize_frame(df: pd.DataFrame) -> dict[str, Any]:
    if df.shape == (1, 1):
        return {"kind": "scalar", "value": _scalar(df.iat[0, 0])}
    if df.shape[1] == 1 and not isinstance(df.index, pd.RangeIndex):
        return {"kind": "mapping", "value": {str(k): _scalar(v) for k, v in df.iloc[:, 0].items()}}
    if df.shape[1] == 2:
        first, second = df.iloc[:, 0], df.iloc[:, 1]
        if not pd.api.types.is_numeric_dtype(first) and pd.api.types.is_numeric_dtype(second):
            return {
                "kind": "mapping",
                "value": {str(k): _scalar(v) for k, v in zip(first, second, strict=False)},
            }
    if df.shape[1] == 1:
        return {"kind": "list", "value": [_scalar(v) for v in df.iloc[:, 0]]}
    rows = [[_scalar(v) for v in row] for row in df.itertuples(index=False)]
    return {"kind": "table", "value": rows}


# ---------------------------------------------------------------------- matching


def _num_close(expected: float, actual: float) -> bool:
    return abs(actual - expected) <= max(ABS_TOL, REL_TOL * abs(expected))


def _scalar_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, float) and isinstance(actual, float):
        return _num_close(expected, actual)
    if isinstance(expected, float) or isinstance(actual, float):
        return False
    return str(expected).casefold() == str(actual).casefold()


def matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """Strict correctness (see module docstring)."""
    if expected["kind"] != actual["kind"]:
        return False
    kind, e, a = expected["kind"], expected["value"], actual["value"]
    if kind == "scalar":
        return _scalar_match(e, a)
    if kind == "mapping":
        el = {k.casefold(): v for k, v in e.items()}
        al = {k.casefold(): v for k, v in a.items()}
        return el.keys() == al.keys() and all(_scalar_match(el[k], al[k]) for k in el)
    if kind == "list":
        return len(e) == len(a) and all(_scalar_match(x, y) for x, y in zip(e, a, strict=False))
    if kind == "table":
        if len(e) != len(a) or (e and len(e[0]) != len(a[0])):
            return False
        return _sorted_rows(e) == _sorted_rows(a)
    return False


def _sorted_rows(rows: list[list[Any]]) -> list[list[str]]:
    return sorted(
        [f"{v:.2f}" if isinstance(v, float) else str(v).casefold() for v in r] for r in rows
    )


def _first_number(canon: dict[str, Any]) -> float | None:
    if canon["kind"] == "scalar" and isinstance(canon["value"], float):
        return float(canon["value"])
    if canon["kind"] == "scalar" and isinstance(canon["value"], str):
        m = re.search(r"-?\d[\d,]*\.?\d*", canon["value"])
        if m:
            try:
                return float(m.group().replace(",", ""))
            except ValueError:
                return None
    if canon["kind"] == "mapping" and len(canon["value"]) == 1:
        v = next(iter(canon["value"].values()))
        return float(v) if isinstance(v, float) else None
    return None


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(ABS_TOL, REL_TOL * abs(b))


def loosely_matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """True when the answer is right up to formatting (see module docstring)."""
    if expected["kind"] == "scalar" and isinstance(expected["value"], float):
        e = expected["value"]
        a = _first_number(actual)
        if a is None:
            return False
        if _close(a, e) or any(round(a, k) == round(e, k) for k in (0, 1, 2)):
            return True
        return any(_close(a * f, e) for f in (100.0, 0.01))
    if expected["kind"] == "scalar":  # a string answer: accept it quoted inside a sentence
        a = actual.get("value")
        want = str(expected["value"]).casefold()
        if actual["kind"] == "mapping":  # "which rep?" answered as {rep: revenue}: right name
            return any(str(k).casefold() == want for k in actual["value"])
        return isinstance(a, str) and want in a.casefold()
    if expected["kind"] == "mapping" and actual["kind"] == "mapping":
        ev = sorted(v for v in expected["value"].values() if isinstance(v, float))
        av = sorted(v for v in actual["value"].values() if isinstance(v, float))
        return len(ev) == len(av) > 0 and all(_close(x, y) for x, y in zip(ev, av, strict=False))
    return False


# ------------------------------------------------------------ unanswerable questions

_REFUSAL = re.compile(
    r"(not available|isn'?t available|is not (?:in|part of)|does not (?:exist|contain|have|include)"
    r"|doesn'?t (?:exist|contain|have|include)|no column|there is no|there are no|cannot|can'?t|"
    r"unable to|not (?:present|found|provided|tracked|recorded)|no data|missing|"
    r"couldn'?t find|could not find|don'?t have|do not have)",
    re.IGNORECASE,
)


def refused_properly(
    needs_clarification: bool, answer: str, success: bool, has_value: bool
) -> bool:
    """Right behaviour for a trick question: ask, or say the field is not there.

    A fabricated value, or a crash with no explanation, is not a correct refusal.
    """
    if needs_clarification:
        return True
    return bool(not has_value and _REFUSAL.search(answer or "") and success)


# --------------------------------------------------------------------- classification


@dataclass
class Outcome:
    """Everything the classifier needs from one agent run."""

    success: bool
    error: str
    code: str
    answer: str
    needs_clarification: bool
    actual: dict[str, Any]


# The sandbox reports a pandas KeyError as just `Execution error: 'col'` (no exception name),
# so a bare quoted key counts as a reference to a name that does not exist.
_MISSING_NAME = re.compile(
    r"(KeyError|not in index|no such column|no such table|has no attribute|Unknown column"
    r"|Referenced column|Binder Error|Catalog Error|undefined name"
    r"|^Execution error: ['\"][^'\"]+['\"]\s*$)",
    re.IGNORECASE | re.MULTILINE,
)


_PROVIDER_ERROR = re.compile(
    r"(Error code: \d{3}|rate.?limit|insufficient|invalid_api_key|authentication|api key"
    r"|connection (?:error|refused)|read timed out|service unavailable|overloaded)",
    re.IGNORECASE,
)


def classify_failure(
    category: str, answerable: bool, expected: dict[str, Any] | None, out: Outcome
) -> tuple[str, str]:
    """Return (taxonomy label, raw detail). Only call this for an incorrect answer."""
    err = out.error or ""
    low = err.lower()

    if out.needs_clarification and answerable:
        return REFUSED, "asked for clarification on an answerable question"
    if not out.code and not out.success:
        if _PROVIDER_ERROR.search(err):
            return PROVIDER, err  # the API call failed: says nothing about the model's ability
        return (OTHER, err) if err else (REFUSED, "no code or answer produced")
    if not out.success:
        if "timed out" in low or "timeout" in low:
            return TIMEOUT, err
        if "syntax error" in low or "compilation error" in low:
            return RUNTIME, err  # broken code, not a blocked operation
        if "is not allowed" in low or "safety check failed" in low or "disallowed" in low:
            return BLOCKED_IMPORT, err
        if _MISSING_NAME.search(err):
            return HALLUCINATED, err
        return RUNTIME, err

    # The code ran and returned something, but it is wrong.
    if not answerable:
        return HALLUCINATED, "returned a value for a field the data does not have"
    if expected is not None and loosely_matches(expected, out.actual):
        return FORMATTING, "value is right up to rounding, units or labelling"
    if category == "filter":
        return WRONG_FILTER, ""
    if category in ("aggregation", "groupby", "join"):
        return WRONG_AGG, ""
    return OTHER, err
