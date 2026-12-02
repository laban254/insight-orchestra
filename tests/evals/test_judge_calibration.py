import csv
import json

import pytest
from app.services import debate_rubric as rubric
from evals import judge_calibration as jc


def test_rubric_is_versioned_and_in_the_prompt():
    assert rubric.RUBRIC_VERSION in rubric.SYSTEM_PROMPT
    for anchor in (0.2, 0.5, 0.8):
        assert anchor in rubric.CONFIDENCE_ANCHORS and anchor in rubric.BUSINESS_VALUE_ANCHORS
        assert f"{anchor}:" in rubric.SYSTEM_PROMPT


def test_buckets():
    assert [rubric.bucket(x) for x in (0.0, 0.39, 0.4, 0.69, 0.7, 1.0)] == [
        "low", "low", "medium", "medium", "high", "high",
    ]  # fmt: skip


def test_kappa_known_values():
    assert jc.cohens_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == pytest.approx(1.0)
    # raters that agree exactly as often as chance predicts
    assert jc.cohens_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    assert jc.cohens_kappa(["a", "a"], ["a", "a"]) is None  # undefined, not a fake 1.0
    assert jc.cohens_kappa([], []) is None


def test_export_is_blind_and_deterministic(tmp_path):
    first = jc.export(tmp_path)
    assert 25 <= len(first) <= 40
    again = jc.build_set()
    assert [i["hypothesis"] for i in first] == [i["hypothesis"] for i in again]
    rows = list(csv.DictReader((tmp_path / "labels.csv").open()))
    assert len(rows) == len(first)
    assert all(r["my_confidence"] == "" and r["my_business_value"] == "" for r in rows)
    assert set(rows[0]) == set(jc.LABEL_COLUMNS)  # no judge scores leak into the labelling file
    assert "Rubric" in (tmp_path / "evidence.md").read_text()


def test_compute_agreement_from_filled_labels(tmp_path):
    jc.export(tmp_path)
    ids = [i["id"] for i in jc.build_set()]
    human = {i: round(0.1 + 0.03 * n, 2) for n, i in enumerate(ids)}
    # judge agrees with the human on ordering but is a bit generous
    judge = {i: {"confidence": min(1.0, v + 0.1), "business_value": v} for i, v in human.items()}
    (tmp_path / "judge_scores.json").write_text(
        json.dumps({"target": "mock", "rubric_version": "1", "scores": judge})
    )
    rows = list(csv.DictReader((tmp_path / "labels.csv").open()))
    with (tmp_path / "labels.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=jc.LABEL_COLUMNS)
        w.writeheader()
        for r in rows:
            r["my_confidence"] = human[r["id"]]
            r["my_business_value"] = human[r["id"]]
            w.writerow(r)
    res = jc.compute(tmp_path)
    assert res["confidence"]["n"] == len(ids)
    assert res["confidence"]["spearman"] == pytest.approx(1.0, abs=0.01)
    assert res["business_value"]["kappa_low_medium_high"] == pytest.approx(1.0)
    assert (tmp_path / "RESULT.md").exists()


def test_compute_refuses_to_report_on_unlabelled_data(tmp_path):
    jc.export(tmp_path)
    (tmp_path / "judge_scores.json").write_text(
        json.dumps({"target": "mock", "rubric_version": "1", "scores": {}})
    )
    res = jc.compute(tmp_path)
    assert "error" in res["confidence"]
