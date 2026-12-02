"""Run the evaluation questions through the real NLQ agents and score the results."""

from __future__ import annotations

import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Any

from app.connectors.sqlite import SQLiteConnector
from app.services.db_nlq_agent import DatabaseNLQAgent
from app.services.nlq_agent import NaturalLanguageQueryAgent
from app.services.sandbox_executor import SandboxExecutor

from .datasets import build_eval_db, load_dataset
from .ground_truth import load_expected
from .questions import QUESTIONS, EvalQuestion
from .scoring import (
    PROVIDER,
    TAXONOMY,
    Outcome,
    canonicalize,
    classify_failure,
    matches,
    refused_properly,
)

NO_VALUE: dict[str, Any] = {"kind": "none", "value": None}
MAX_CONSECUTIVE_PROVIDER_ERRORS = 3


class ProviderUnavailable(RuntimeError):
    """The provider kept failing (bad key, no balance, outage): the run would measure nothing."""


def _has_value(canon: dict[str, Any]) -> bool:
    return canon["kind"] not in ("none", "other")


def run_question(
    q: EvalQuestion,
    llm: Any,
    expected: dict[str, Any],
    sandbox: SandboxExecutor,
    connector: SQLiteConnector | None,
) -> dict[str, Any]:
    """Run one question and return a result record (JSON-serialisable)."""
    tokens0 = float(getattr(llm, "total_tokens", 0))
    cost0 = float(getattr(llm, "total_cost", 0.0))
    started = time.perf_counter()

    code = answer = error = ""
    success = needs_clarification = False
    actual = NO_VALUE

    if q.path == "pandas":
        agent = NaturalLanguageQueryAgent(llm_service=llm, sandbox=sandbox)
        resp = agent.run(load_dataset(q.dataset), q.question)
        code, answer, error = resp.code or "", resp.answer or "", resp.error or ""
        success, needs_clarification = resp.execution_success, resp.needs_clarification
        if success and not needs_clarification:
            actual = canonicalize(resp.data_result)
    else:
        assert connector is not None
        sql_agent = DatabaseNLQAgent(llm_service=llm)
        sql_resp = sql_agent.run(connector, connector.get_schema(), q.question)
        code, answer, error = sql_resp.sql or "", sql_resp.answer or "", sql_resp.error or ""
        success, needs_clarification = sql_resp.execution_success, sql_resp.needs_clarification
        if success and code:
            try:  # score the data the generated SQL returns, not the prose around it
                actual = canonicalize(connector.execute_query(code))
            except Exception as exc:  # noqa: BLE001
                success, error = False, f"re-execution failed: {exc}"

    latency = time.perf_counter() - started
    outcome = Outcome(success, error, code, answer, needs_clarification, actual)

    if q.answerable:
        correct = success and not needs_clarification and matches(expected, actual)
    else:
        correct = refused_properly(needs_clarification, answer, success, _has_value(actual))

    failure, detail = ("", "")
    if not correct:
        failure, detail = classify_failure(
            q.category, q.answerable, expected if q.answerable else None, outcome
        )

    return {
        "id": q.id,
        "path": q.path,
        "dataset": q.dataset,
        "category": q.category,
        "question": q.question,
        "correct": correct,
        "executed": success,
        "failure": failure,
        "failure_detail": detail[:400],
        "code": code,
        "answer": answer[:400],
        "actual": actual,
        "expected": expected,
        "latency_s": round(latency, 3),
        "tokens": int(float(getattr(llm, "total_tokens", 0)) - tokens0),
        "cost_usd": round(float(getattr(llm, "total_cost", 0.0)) - cost0, 6),
    }


def run_eval(
    llm: Any,
    questions: list[EvalQuestion] | None = None,
    work_dir: Path | None = None,
    sandbox_timeout: int = 30,
    on_result: Any = None,
) -> list[dict[str, Any]]:
    """Run `questions` (default: all) against one LLM service. Sequential on purpose."""
    questions = QUESTIONS if questions is None else questions
    expected = load_expected()
    sandbox = SandboxExecutor(timeout_seconds=sandbox_timeout)

    connector: SQLiteConnector | None = None
    if any(q.path == "sql" for q in questions):
        import tempfile

        base = work_dir or Path(tempfile.mkdtemp(prefix="io-eval-"))
        connector = SQLiteConnector()
        connector.connect(str(build_eval_db(Path(base) / "eval.sqlite")))

    records: list[dict[str, Any]] = []
    streak = 0
    for q in questions:
        rec = run_question(q, llm, expected[q.id], sandbox, connector)
        records.append(rec)
        if on_result:
            on_result(rec)
        streak = streak + 1 if rec["failure"] == PROVIDER else 0
        if streak >= MAX_CONSECUTIVE_PROVIDER_ERRORS:
            raise ProviderUnavailable(rec["failure_detail"])
    return records


def summarise(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-question records into headline numbers."""

    def rate(rows: list[dict[str, Any]], key: str = "correct") -> float | None:
        return round(sum(1 for r in rows if r[key]) / len(rows), 4) if rows else None

    answerable = [r for r in records if r["category"] != "trick"]
    tricks = [r for r in records if r["category"] == "trick"]
    latencies = [r["latency_s"] for r in records]
    failures = Counter(r["failure"] for r in records if not r["correct"])
    return {
        "questions": len(records),
        "correct": sum(1 for r in records if r["correct"]),
        "accuracy": rate(records),
        "accuracy_answerable": rate(answerable),
        "accuracy_trick": rate(tricks),
        "accuracy_pandas": rate([r for r in records if r["path"] == "pandas"]),
        "accuracy_sql": rate([r for r in records if r["path"] == "sql"]),
        "by_category": {
            c: rate([r for r in records if r["category"] == c])
            for c in sorted({r["category"] for r in records})
        },
        "execution_success_rate": rate(answerable, "executed"),
        "latency_median_s": round(statistics.median(latencies), 2) if latencies else None,
        "latency_p90_s": round(sorted(latencies)[int(0.9 * (len(latencies) - 1))], 2)
        if latencies
        else None,
        "tokens_total": sum(r["tokens"] for r in records),
        "cost_usd_total": round(sum(r["cost_usd"] for r in records), 4),
        "failures": {label: failures.get(label, 0) for label in TAXONOMY if failures.get(label)},
    }
