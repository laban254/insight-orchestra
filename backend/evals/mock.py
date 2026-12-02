"""A scriptable stand-in for LLMService, so the harness can be tested without API keys."""

from __future__ import annotations

import re
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from app.services.llm_service import LLMProvider

from .questions import QUESTIONS, EvalQuestion

_QUESTION_RE = re.compile(r"(?:User Question|Original question|Question):\s*(.+)")

Responder = Callable[[EvalQuestion], dict[str, Any]]


def oracle(q: EvalQuestion) -> dict[str, Any]:
    """Answer with the reference code: what a perfect model would write."""
    if not q.answerable:
        return {
            "reasoning": "field not in data",
            "code": "",
            "sql": "",
            "needs_clarification": True,
            "clarification_question": f"The data has no {q.missing} column.",
        }
    return {
        "reasoning": "reference",
        "code": q.reference,
        "sql": q.reference,
        "needs_clarification": False,
        "clarification_question": None,
    }


class MockLLM:
    """Duck-types the parts of LLMService the NLQ agents use."""

    def __init__(
        self, responder: Responder = oracle, overrides: dict[str, Responder] | None = None
    ):
        self.config = SimpleNamespace(provider=LLMProvider.OPENAI, model="mock")
        self.total_tokens = 0
        self.total_cost = 0.0
        self.responder = responder
        self.overrides = overrides or {}
        self.calls = 0

    def complete_json(self, system_prompt: str, user_prompt: str, use_fallback: bool = False):
        self.calls += 1
        self.total_tokens += 100
        match = _QUESTION_RE.search(user_prompt)
        text = match.group(1).strip() if match else ""
        path = "sql" if "SQL analyst" in system_prompt else "pandas"
        for q in QUESTIONS:
            if q.question == text and q.path == path:
                return (self.overrides.get(q.id) or self.responder)(q)
        raise ValueError(f"MockLLM does not know this question: {text!r}")
