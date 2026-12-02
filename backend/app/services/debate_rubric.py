"""The Debate Manager's scoring rubric, written down.

The Debate Manager asks an LLM to score each hypothesis on two 0-1 scales. A score only means
something if everyone (the model, a human labeller, a reviewer) reads the scale the same way, so
the anchors live here, are versioned, and are the exact text the model is given.

Change the wording => bump RUBRIC_VERSION, re-label, and re-run the calibration
(docs/evals/judge-calibration/README.md) before trusting the new scores.
"""

RUBRIC_VERSION = "1"

# What each anchor means. Scores between anchors are interpolated; nothing above 0.9
# without an explicit justification.
CONFIDENCE_ANCHORS: dict[float, str] = {
    0.2: (
        "Mostly unsupported. The statistics are silent on the claim, point the other way, or "
        "the numbers quoted in the claim do not appear in them."
    ),
    0.5: (
        "Partly supported. The statistics lean the claimed way but weakly (small effect, small "
        "group, wide spread), or the claim goes beyond them (a cause inferred from a correlation)."
    ),
    0.8: (
        "Directly supported. The named column(s), the direction and roughly the size of the "
        "effect all appear in the statistics (for example |r| above 0.5, or a clear gap between "
        "group means on a reasonable sample), and the claim does not overreach."
    ),
}

BUSINESS_VALUE_ANCHORS: dict[float, str] = {
    0.2: (
        "Trivial or not actionable. Describes the data (an ID column, a restated total) or "
        "nobody could change a decision because of it."
    ),
    0.5: (
        "Useful context. It informs a decision, but indirectly, with small stakes, or with no "
        "obvious owner or next step."
    ),
    0.8: (
        "Directly actionable on a core lever (revenue, cost, churn, retention, quality) with a "
        "clear action someone could take this quarter."
    ),
}

# Buckets used when comparing the judge with a human (Cohen's kappa).
LOW_MAX = 0.4
MEDIUM_MAX = 0.7


def bucket(score: float) -> str:
    """low (< 0.4), medium (0.4 - 0.7), high (>= 0.7)."""
    if score < LOW_MAX:
        return "low"
    if score < MEDIUM_MAX:
        return "medium"
    return "high"


def _anchors(anchors: dict[float, str]) -> str:
    return "\n".join(f"    {score}: {text}" for score, text in anchors.items())


SYSTEM_PROMPT = f"""You are a data science auditor evaluating hypotheses against actual data evidence.
(rubric v{RUBRIC_VERSION})

Score each hypothesis on two scales from 0.0 to 1.0.

confidence: how strongly do the provided statistics support the claim exactly as written?
{_anchors(CONFIDENCE_ANCHORS)}

business_value: if the claim is true, how much would it change a decision someone can take?
{_anchors(BUSINESS_VALUE_ANCHORS)}

Use the anchors: score 0.2, 0.5 or 0.8 when one fits and move between them only when the
evidence is clearly in between. Be a skeptical auditor, not a cheerleader. Reserve confidence
above 0.9 for claims backed by strong, unambiguous statistical evidence (for example a
correlation with |r| > 0.7 on a reasonably sized sample) and justify it explicitly in
statistical_argument. Small samples, weak correlations or descriptive-only observations should
score well below 1.0.

OUTPUT (JSON only):
{{
  "scored_hypotheses": [
    {{
      "hypothesis": "...",
      "confidence": 0.5,
      "business_value": 0.5,
      "statistical_argument": "cite the specific stat that supports or undermines this",
      "business_argument": "explain the business impact"
    }}
  ]
}}"""
