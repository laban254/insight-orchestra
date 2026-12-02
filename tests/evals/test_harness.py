"""Tests for the NLQ evaluation harness. No API keys: the LLM is a scripted mock."""

import json

import pandas as pd
import pytest
from app.services.nlq_agent import NaturalLanguageQueryAgent
from evals import scoring as sc
from evals.ground_truth import compute_expected, load_expected
from evals.mock import MockLLM, oracle
from evals.questions import QUESTIONS, by_id
from evals.runner import ProviderUnavailable, run_eval, summarise

# --------------------------------------------------------------- question set


def test_question_set_is_well_formed():
    ids = [q.id for q in QUESTIONS]
    assert len(ids) == len(set(ids))
    assert 30 <= len(QUESTIONS) <= 50
    assert {q.category for q in QUESTIONS} == {"aggregation", "groupby", "filter", "join", "trick"}
    for q in QUESTIONS:
        if q.answerable:
            assert q.reference, q.id
        else:
            assert q.missing and not q.reference, q.id


def test_no_question_triggers_the_chart_path():
    # The eval scores data answers; a plot keyword would send a question down the chart path.
    for q in QUESTIONS:
        assert not NaturalLanguageQueryAgent._is_plot_question(q.question), q.id


def test_frozen_expected_answers_match_the_reference_code():
    """If this fails the demo data or a reference changed: re-run `python -m evals.ground_truth`
    and review the diff to expected.json."""
    assert json.loads(json.dumps(compute_expected())) == load_expected()


def test_trick_questions_really_name_a_missing_field():
    from evals.datasets import load_dataset

    for q in QUESTIONS:
        if not q.answerable and q.path == "pandas":
            cols = " ".join(load_dataset(q.dataset).columns).lower()
            assert q.missing.lower().replace(" ", "_") not in cols, q.id


# -------------------------------------------------------------------- scoring


def test_canonicalize_shapes():
    assert sc.canonicalize(3) == {"kind": "scalar", "value": 3.0}
    assert sc.canonicalize(pd.Series([5.0]))["kind"] == "scalar"
    m = sc.canonicalize(pd.Series({"a": 1, "b": 2}))
    assert m == {"kind": "mapping", "value": {"a": 1.0, "b": 2.0}}
    frame = pd.DataFrame({"region": ["N", "S"], "revenue": [1.5, 2.5]})
    assert sc.canonicalize(frame)["value"] == {"N": 1.5, "S": 2.5}
    assert sc.canonicalize(None)["kind"] == "none"
    assert sc.canonicalize(object())["kind"] == "other"  # never raises


def test_numeric_tolerance_rule():
    e = {"kind": "scalar", "value": 100.0}
    assert sc.matches(e, {"kind": "scalar", "value": 100.009})
    assert not sc.matches(e, {"kind": "scalar", "value": 100.5})
    big = {"kind": "scalar", "value": 6593152.73}
    assert sc.matches(big, {"kind": "scalar", "value": 6593152.7})
    assert not sc.matches(big, {"kind": "scalar", "value": 6592000.0})


def test_mapping_and_string_matching_is_case_insensitive_and_order_free():
    e = {"kind": "mapping", "value": {"North": 1.0, "South": 2.0}}
    assert sc.matches(e, {"kind": "mapping", "value": {"south": 2.0, "north": 1.0}})
    assert not sc.matches(e, {"kind": "mapping", "value": {"North": 1.0}})
    assert sc.matches(
        {"kind": "scalar", "value": "Gadget X"}, {"kind": "scalar", "value": "gadget x"}
    )


def test_formatting_is_looser_than_correctness():
    e = {"kind": "scalar", "value": 16.375}
    fraction = {"kind": "scalar", "value": 0.16375}
    assert not sc.matches(e, fraction)
    assert sc.loosely_matches(e, fraction)  # percent vs fraction
    assert sc.loosely_matches(e, {"kind": "scalar", "value": 16.0})  # rounded
    assert not sc.loosely_matches(e, {"kind": "scalar", "value": 40.0})


def test_refusal_needs_an_honest_statement_not_a_made_up_number():
    assert sc.refused_properly(True, "", True, False)
    assert sc.refused_properly(False, "There is no discount column.", True, False)
    assert not sc.refused_properly(False, "The answer is 12.", True, True)
    assert not sc.refused_properly(False, "Execution error", False, False)


# ------------------------------------------------- end to end through the agent


def _code(text):
    return lambda q: {
        **oracle(q),
        "code": text,
        "sql": text,
        "needs_clarification": False,
        "clarification_question": None,
    }


def _asks(q):
    return {**oracle(q), "needs_clarification": True, "clarification_question": "Which one?"}


# (question id, scripted model answer, expected failure label)
INJECTED = [
    ("p01", _code('result = df["revenue"].mean()'), sc.WRONG_AGG),
    ("p08", _code('result = int((df["quantity"] > 30).sum())'), sc.WRONG_FILTER),
    ("p23", _code('result = df["churn_risk"].mean()'), sc.FORMATTING),
    ("p35", _code('result = df["revenue"].sum()'), sc.HALLUCINATED),  # trick: invents a number
    ("p02", _code('result = df["no_such_column"].mean()'), sc.HALLUCINATED),
    ("p03", _code("result = 1 / 0"), sc.RUNTIME),
    ("p09", _code("result = __import__('os').getcwd()"), sc.BLOCKED_IMPORT),
    ("p13", _asks, sc.REFUSED),
    ("s02", _code("SELECT * FROM no_such_table"), sc.HALLUCINATED),
    ("s03", _code("SELECT SUM(quantity) FROM sales"), sc.WRONG_AGG),
]


@pytest.fixture(scope="module")
def injected_records():
    overrides = {qid: fn for qid, fn, _ in INJECTED}
    questions = [by_id(qid) for qid, _, _ in INJECTED]
    return {r["id"]: r for r in run_eval(MockLLM(overrides=overrides), questions)}


@pytest.mark.parametrize(("qid", "_fn", "label"), INJECTED, ids=[i[0] for i in INJECTED])
def test_injected_failure_gets_the_right_taxonomy_label(injected_records, qid, _fn, label):
    rec = injected_records[qid]
    assert not rec["correct"], rec
    assert rec["failure"] == label, rec


def test_a_perfect_model_scores_100_percent_on_a_subset_of_every_kind():
    ids = ["p01", "p04", "p05", "p09", "p23", "p36", "s01", "s06", "s10"]
    records = run_eval(MockLLM(), [by_id(i) for i in ids])
    summary = summarise(records)
    assert summary["accuracy"] == 1.0, [r for r in records if not r["correct"]]
    assert summary["failures"] == {}
    assert summary["tokens_total"] > 0


def test_timeouts_are_classified():
    q = by_id("p03")
    records = run_eval(
        MockLLM(overrides={"p03": _code("result = sum(1 for _ in iter(int, 1))")}),
        [q],
        sandbox_timeout=2,
    )
    assert records[0]["failure"] == sc.TIMEOUT, records[0]


class _BrokenProvider(MockLLM):
    def complete_json(self, system_prompt, user_prompt, use_fallback=False):
        raise RuntimeError("Error code: 401 - invalid_api_key")


def test_provider_errors_are_not_scored_as_model_failures():
    q = by_id("p01")
    with pytest.raises(ProviderUnavailable):
        run_eval(_BrokenProvider(), [q] * 3)
    records = run_eval(_BrokenProvider(), [q] * 2)  # below the abort threshold
    assert {r["failure"] for r in records} == {sc.PROVIDER}


def test_loose_match_rejects_a_genuinely_different_number():
    """249.75 vs 249.05 is a wrong filter, not a formatting slip (0.3% off)."""
    from evals.scoring import loosely_matches

    exp = {"kind": "scalar", "value": 249.05465753424656}
    assert not loosely_matches(exp, {"kind": "scalar", "value": 249.75352059925095})
    assert loosely_matches(exp, {"kind": "scalar", "value": 249.05})  # rounding
    assert loosely_matches(exp, {"kind": "scalar", "value": 249.0})
    assert loosely_matches({"kind": "scalar", "value": 0.25}, {"kind": "scalar", "value": 25.0})


def test_rescore_relabels_only_failures_and_keeps_correctness():
    from evals.rescore import rescore

    rec = {
        "id": "x",
        "category": "filter",
        "correct": False,
        "failure": "correct_code_wrong_formatting",
        "expected": {"kind": "scalar", "value": 249.05465753424656},
        "actual": {"kind": "scalar", "value": 249.75352059925095},
        "executed": True,
        "path": "pandas",
        "latency_s": 1.0,
        "tokens": 10,
        "cost_usd": 0.0,
    }
    ok = {
        "id": "y",
        "category": "filter",
        "correct": True,
        "failure": None,
        "executed": True,
        "path": "pandas",
        "latency_s": 1.0,
        "tokens": 10,
        "cost_usd": 0.0,
    }
    payload = {"records": [rec, ok]}
    assert rescore(payload) == 1
    assert rec["failure"] == "wrong_filter" and rec["correct"] is False
    assert ok["correct"] is True


def test_loose_match_accepts_the_right_name_returned_inside_a_mapping():
    from evals.scoring import loosely_matches

    exp = {"kind": "scalar", "value": "Rep_3"}
    assert loosely_matches(exp, {"kind": "mapping", "value": {"Rep_3": 415531.07}})
    assert not loosely_matches(exp, {"kind": "mapping", "value": {"Rep_9": 1.0}})
