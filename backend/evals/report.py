"""Build docs/evals/REPORT.md from the saved result files.

`python -m evals.report` uses the newest full (non-subset) run for each target.
Hand-written commentary on individual failures goes in docs/evals/annotations.json
as {"<target>::<question id>": "why this was wrong"}.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .questions import QUESTIONS
from .scoring import TAXONOMY

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "docs" / "evals"
RESULTS_DIR = EVAL_DIR / "results"


def latest_full_runs(results_dir: Path = RESULTS_DIR) -> dict[str, dict[str, Any]]:
    """Newest full run per target, keyed by target string."""
    runs: dict[str, dict[str, Any]] = {}
    for path in sorted(results_dir.glob("*.json")):  # filenames end in a UTC timestamp
        data = json.loads(path.read_text())
        if data["meta"].get("subset"):
            continue
        data["_file"] = path.name
        runs[data["meta"]["target"]] = data
    return runs


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def _summary_table(runs: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "| Model | Accuracy | Answerable | Trick questions | pandas | SQL | Ran OK | "
        "Median latency | Tokens | Est. cost |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for target, run in runs.items():
        s = run["summary"]
        lines.append(
            f"| `{target}` | **{_pct(s['accuracy'])}** ({s['correct']}/{s['questions']}) | "
            f"{_pct(s['accuracy_answerable'])} | {_pct(s['accuracy_trick'])} | "
            f"{_pct(s['accuracy_pandas'])} | {_pct(s['accuracy_sql'])} | "
            f"{_pct(s['execution_success_rate'])} | {s['latency_median_s']}s | "
            f"{s['tokens_total']:,} | ${s['cost_usd_total']:.3f} |"
        )
    return lines


def _category_table(runs: dict[str, dict[str, Any]]) -> list[str]:
    cats = sorted({c for r in runs.values() for c in r["summary"]["by_category"]})
    lines = ["| Model | " + " | ".join(cats) + " |", "|---|" + "---|" * len(cats)]
    for target, run in runs.items():
        by = run["summary"]["by_category"]
        lines.append(f"| `{target}` | " + " | ".join(_pct(by.get(c)) for c in cats) + " |")
    return lines


def _failure_table(runs: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "| Failure class | " + " | ".join(f"`{t}`" for t in runs) + " |",
        "|---|" + "---|" * len(runs),
    ]
    for label in TAXONOMY:
        counts = [run["summary"]["failures"].get(label, 0) for run in runs.values()]
        if any(counts):
            lines.append(f"| {label} | " + " | ".join(str(c) for c in counts) + " |")
    return lines


def _fmt_value(canon: dict[str, Any]) -> str:
    text = json.dumps(canon["value"])
    return text if len(text) <= 160 else text[:157] + "..."


def _examples(
    runs: dict[str, dict[str, Any]], annotations: dict[str, str], limit: int = 5
) -> list[str]:
    """Annotated examples first, then one failure per remaining class, up to `limit`."""
    picked: list[tuple[str, dict[str, Any]]] = []
    seen_keys: set[str] = set()
    by_key = {
        f"{t}::{r['id']}": (t, r)
        for t, run in runs.items()
        for r in run["records"]
        if not r["correct"]
    }
    for key in annotations:
        if key in by_key and len(picked) < limit:
            picked.append(by_key[key])
            seen_keys.add(key)
    seen_classes = {r["failure"] for _, r in picked}
    for key, (t, r) in by_key.items():
        if len(picked) >= limit:
            break
        if key not in seen_keys and r["failure"] not in seen_classes:
            picked.append((t, r))
            seen_classes.add(r["failure"])
            seen_keys.add(key)

    out: list[str] = []
    for i, (target, r) in enumerate(picked, 1):
        why = annotations.get(f"{target}::{r['id']}", "")
        out += [
            f"### {i}. `{target}` · {r['id']} · {r['failure']}",
            "",
            f"**Question** ({r['dataset']}): {r['question']}",
            "",
            "```python" if r["path"] == "pandas" else "```sql",
            r["code"] or "(no code produced)",
            "```",
            "",
            f"- **Expected:** `{_fmt_value(r['expected'])}`",
            f"- **Got:** `{_fmt_value(r['actual'])}`"
            + (f"  \n- **Error:** `{r['failure_detail'][:200]}`" if r["failure_detail"] else ""),
            f"- **Why:** {why}" if why else "- **Why:** (auto-classified; see taxonomy)",
            "",
        ]
    return out


def build_report(runs: dict[str, dict[str, Any]], annotations: dict[str, str]) -> str:
    n = len(QUESTIONS)
    pandas_n = sum(q.path == "pandas" for q in QUESTIONS)
    trick_n = sum(q.category == "trick" for q in QUESTIONS)
    when = ", ".join(sorted({r["meta"]["run_at"][:10] for r in runs.values()}))
    lines = [
        "# NLQ evaluation report",
        "",
        f"{n} questions ({pandas_n} pandas over the five demo datasets, {n - pandas_n} SQL with joins; "
        f"{trick_n} are trick questions about fields that do not exist). Ground truth comes from "
        "hand-written reference code, never an LLM. Runs on " + when + ". "
        "Method and scoring rules: [README](README.md).",
        "",
        "## Accuracy by model",
        "",
        *_summary_table(runs),
        "",
        "Cost is the agent's own estimate from token counts and its built-in price table "
        "(unknown models fall back to a default price), so read it as order-of-magnitude. "
        "One run per model at temperature 0.1: differences of a few points are within run-to-run noise.",
        "",
        "## Accuracy by question type",
        "",
        *_category_table(runs),
        "",
        "## Failure breakdown",
        "",
        *_failure_table(runs),
        "",
        "## Annotated failures",
        "",
        *_examples(runs, annotations),
        "## Reproduce",
        "",
        "```bash",
        "make eval EVAL_TARGETS='openai:gpt-4o-mini deepseek:deepseek-chat'   # needs API keys",
        "make eval-report",
        "```",
        "",
        "Raw per-question results (generated code, expected vs actual, latency, tokens) are in "
        "`docs/evals/results/`.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    runs = latest_full_runs()
    if not runs:
        print("no full result files in docs/evals/results/", file=sys.stderr)
        return 1
    ann_path = EVAL_DIR / "annotations.json"
    annotations = json.loads(ann_path.read_text()) if ann_path.exists() else {}
    (EVAL_DIR / "REPORT.md").write_text(build_report(runs, annotations))
    print(f"wrote {EVAL_DIR / 'REPORT.md'} from {len(runs)} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
