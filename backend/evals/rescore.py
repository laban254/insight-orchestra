"""Re-classify the failures in a saved result file after a scoring-rule change.

Only the failure *label* of already-wrong answers can change; correctness is never altered, and
the model is not called again. Usage: python -m evals.rescore docs/evals/results/<file>.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .runner import summarise
from .scoring import FORMATTING, WRONG_AGG, WRONG_FILTER, loosely_matches


def rescore(payload: dict) -> int:
    """Return how many records changed label."""
    changed = 0
    for r in payload["records"]:
        if r["correct"] or r.get("failure") != FORMATTING:
            continue
        if r.get("expected") and r.get("actual") and loosely_matches(r["expected"], r["actual"]):
            continue
        r["failure"] = WRONG_FILTER if r["category"] == "filter" else WRONG_AGG
        r["failure_detail"] = ""
        changed += 1
    payload["summary"] = summarise(payload["records"])
    return changed


def main() -> None:
    for name in sys.argv[1:]:
        path = Path(name)
        payload = json.loads(path.read_text())
        n = rescore(payload)
        path.write_text(json.dumps(payload, indent=2))
        print(f"{path.name}: {n} label(s) changed")


if __name__ == "__main__":
    main()
