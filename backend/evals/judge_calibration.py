"""Calibrate the Debate Manager (an LLM judge) against a human's scores.

    python -m evals.judge_calibration export            # writes labels.csv + evidence.md (blank)
    python -m evals.judge_calibration judge --target ollama:qwen2.5:1.5b
    python -m evals.judge_calibration compute           # after you filled labels.csv

The labelling file deliberately does NOT contain the judge's scores, so labelling is blind.
Hypotheses come from the deterministic heuristic generator, so the set is reproducible.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
from app.services import debate_rubric as rubric
from app.services.adk_agents import DebateManagerAgent, HypothesisBotAgent

from .datasets import load_dataset

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "docs" / "evals" / "judge-calibration"
DATASETS = ["customers", "employees", "movies", "sales", "weather"]
PER_DATASET = 8
LABEL_COLUMNS = ["id", "dataset", "hypothesis", "my_confidence", "my_business_value"]


def build_set(per_dataset: int = PER_DATASET) -> list[dict[str, str]]:
    """Deterministic hypotheses (with the statistics that back them) from the demo datasets."""
    items: list[dict[str, str]] = []
    for name in DATASETS:
        df = load_dataset(name)
        hyps = HypothesisBotAgent._generate_fallback_hypotheses(None, df)["hypotheses"]  # type: ignore[arg-type]
        stats = HypothesisBotAgent._build_stats_summary(df)
        for hyp in hyps[:per_dataset]:
            items.append(
                {
                    "id": f"h{len(items) + 1:02d}",
                    "dataset": name,
                    "hypothesis": hyp,
                    "stats": stats,
                }
            )
    return items


def export(out_dir: Path = OUT_DIR) -> list[dict[str, str]]:
    items = build_set()
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "labels.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(LABEL_COLUMNS)
        for it in items:
            w.writerow([it["id"], it["dataset"], it["hypothesis"], "", ""])

    lines = [
        "# Evidence for labelling",
        "",
        "Score each hypothesis in `labels.csv` from 0.0 to 1.0 using the rubric below, judging only",
        "from the statistics shown for its dataset. Leave the judge's scores alone: they are kept",
        "elsewhere so your labels stay independent.",
        "",
        f"## Rubric (v{rubric.RUBRIC_VERSION})",
        "",
        "**my_confidence**: how strongly do the statistics support the claim exactly as written?",
        "",
        *[f"- **{k}**: {v}" for k, v in rubric.CONFIDENCE_ANCHORS.items()],
        "",
        "**my_business_value**: if true, how much would it change a decision someone can take?",
        "",
        *[f"- **{k}**: {v}" for k, v in rubric.BUSINESS_VALUE_ANCHORS.items()],
        "",
    ]
    for name in DATASETS:
        stats = next(it["stats"] for it in items if it["dataset"] == name)
        lines += [f"## Statistics: {name}", "", "```", stats, "```", ""]
    (out_dir / "evidence.md").write_text("\n".join(lines))
    return items


def judge(target: str, out_dir: Path = OUT_DIR, llm: Any = None) -> dict[str, Any]:
    """Score the exported hypotheses with the real Debate Manager and save the scores."""
    from .run import build_llm

    llm = llm or build_llm(target)
    items = build_set()
    scores: dict[str, Any] = {}
    for name in DATASETS:
        group = [it for it in items if it["dataset"] == name]
        result = DebateManagerAgent("judge", llm_service=llm).run(
            [it["hypothesis"] for it in group], data_stats=group[0]["stats"]
        )
        by_text = {s.get("hypothesis"): s for s in result["scored_hypotheses"]}
        for it in group:
            s = by_text.get(it["hypothesis"]) or {}
            scores[it["id"]] = {
                "confidence": s.get("confidence"),
                "business_value": s.get("business_value"),
            }
    payload = {
        "target": target,
        "rubric_version": rubric.RUBRIC_VERSION,
        "scores": scores,
    }
    (out_dir / "judge_scores.json").write_text(json.dumps(payload, indent=1) + "\n")
    return payload


# ------------------------------------------------------------------ agreement


def cohens_kappa(a: list[str], b: list[str]) -> float | None:
    """Unweighted Cohen's kappa for two raters over the same items."""
    n = len(a)
    if n == 0:
        return None
    labels = sorted(set(a) | set(b))
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    expected = sum((a.count(lbl) / n) * (b.count(lbl) / n) for lbl in labels)
    if expected == 1:
        return None  # both raters used one label throughout: kappa is undefined
    return (observed - expected) / (1 - expected)


def _agreement(human: list[float], judge: list[float]) -> dict[str, Any]:
    spearman = pd.Series(human).corr(pd.Series(judge), method="spearman")
    kappa = cohens_kappa([rubric.bucket(x) for x in human], [rubric.bucket(x) for x in judge])
    mad = sum(abs(h - j) for h, j in zip(human, judge, strict=True)) / len(human)
    return {
        "n": len(human),
        "spearman": None if pd.isna(spearman) else round(float(spearman), 3),
        "kappa_low_medium_high": None if kappa is None else round(kappa, 3),
        "mean_abs_difference": round(mad, 3),
        "human_mean": round(sum(human) / len(human), 3),
        "judge_mean": round(sum(judge) / len(judge), 3),
    }


def compute(out_dir: Path = OUT_DIR, min_items: int = 10) -> dict[str, Any]:
    """Compare the filled-in labels with the judge. Only rows with both scores count."""
    judged = json.loads((out_dir / "judge_scores.json").read_text())
    with (out_dir / "labels.csv").open() as fh:
        rows = list(csv.DictReader(fh))

    result: dict[str, Any] = {
        "judge": judged["target"],
        "rubric_version": judged["rubric_version"],
        "labelled_rows": 0,
    }
    for human_col, judge_key in (
        ("my_confidence", "confidence"),
        ("my_business_value", "business_value"),
    ):
        human: list[float] = []
        model: list[float] = []
        for r in rows:
            j = judged["scores"].get(r["id"], {}).get(judge_key)
            if r[human_col].strip() and j is not None:
                human.append(float(r[human_col]))
                model.append(float(j))
        key = judge_key
        if len(human) < min_items:
            result[key] = {"n": len(human), "error": f"need at least {min_items} labelled rows"}
        else:
            result[key] = _agreement(human, model)
        result["labelled_rows"] = max(result["labelled_rows"], len(human))
    (out_dir / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out_dir / "RESULT.md").write_text(_result_markdown(result))
    return result


def _result_markdown(res: dict[str, Any]) -> str:
    lines = [
        "# Judge calibration result",
        "",
        f"Judge: `{res['judge']}` · rubric v{res['rubric_version']} · "
        f"{res['labelled_rows']} hypotheses labelled by hand.",
        "",
        "| Scale | n | Spearman | Cohen's kappa (low/med/high) | Mean abs. diff | Human mean | Judge mean |",
        "|---|---|---|---|---|---|---|",
    ]
    for key in ("confidence", "business_value"):
        r = res[key]
        if "error" in r:
            lines.append(f"| {key} | {r['n']} | {r['error']} | | | | |")
        else:
            lines.append(
                f"| {key} | {r['n']} | {r['spearman']} | {r['kappa_low_medium_high']} | "
                f"{r['mean_abs_difference']} | {r['human_mean']} | {r['judge_mean']} |"
            )
    lines += [
        "",
        "With about 30 items these estimates are noisy (a Spearman of 0.5 on 30 points has a wide",
        "confidence interval), so treat them as a sanity check on the judge, not a precise number.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("export")
    j = sub.add_parser("judge")
    j.add_argument("--target", required=True, help="provider:model")
    sub.add_parser("compute")
    args = ap.parse_args(argv)

    if args.cmd == "export":
        items = export()
        print(f"wrote {len(items)} hypotheses to {OUT_DIR}/labels.csv; fill in the blank columns")
    elif args.cmd == "judge":
        payload = judge(args.target)
        done = sum(1 for s in payload["scores"].values() if s["confidence"] is not None)
        print(f"judge scored {done}/{len(payload['scores'])} hypotheses")
    else:
        print(json.dumps(compute(), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
