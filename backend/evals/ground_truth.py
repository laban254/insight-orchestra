"""Compute the reference answers from the hand-written reference code.

Nothing here calls an LLM. `expected.json` is a frozen snapshot of the output so a change in
the demo data or a reference-code edit shows up in review (and in a test).
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .datasets import build_eval_db, load_dataset
from .questions import QUESTIONS, EvalQuestion
from .scoring import canonicalize

EXPECTED_PATH = Path(__file__).with_name("expected.json")


def run_reference(q: EvalQuestion, db_path: Path | None = None) -> Any:
    """Execute the reference code for one answerable question and return the raw result."""
    if not q.answerable:
        raise ValueError(f"{q.id} is a trick question and has no reference answer")
    if q.path == "sql":
        assert db_path is not None, "SQL questions need the eval database"
        con = sqlite3.connect(db_path)
        try:
            return pd.read_sql_query(q.reference, con)
        finally:
            con.close()
    scope: dict[str, Any] = {"df": load_dataset(q.dataset), "pd": pd, "np": np}
    exec(q.reference, scope)  # noqa: S102 - trusted, version-controlled reference code
    return scope["result"]


def compute_expected() -> dict[str, Any]:
    """Canonical expected answer for every question (trick questions map to a marker)."""
    expected: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        db = build_eval_db(Path(tmp) / "eval.sqlite")
        for q in QUESTIONS:
            if q.answerable:
                expected[q.id] = canonicalize(run_reference(q, db))
            else:
                expected[q.id] = {"kind": "unanswerable", "value": q.missing}
    return expected


def load_expected() -> dict[str, Any]:
    return json.loads(EXPECTED_PATH.read_text())  # type: ignore[no-any-return]


def freeze() -> None:
    """Rewrite expected.json from the reference code. Review the diff before committing."""
    EXPECTED_PATH.write_text(json.dumps(compute_expected(), indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    freeze()
    print(f"wrote {EXPECTED_PATH}")
