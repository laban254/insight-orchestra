"""CLI: `python -m evals.run --target openai:gpt-4o-mini [--target ...]`.

Targets are `provider:model`. API keys come from the environment (or backend/.env):
OPENAI_API_KEY, ANTHROPIC_API_KEY, DEEPSEEK_API_KEY; OLLAMA_BASE_URL for Ollama.
Results are written to docs/evals/results/ and never overwrite an earlier run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from app.services.llm_service import LLMConfig, LLMProvider, LLMService

from .questions import QUESTIONS
from .runner import ProviderUnavailable, run_eval, summarise

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "docs" / "evals" / "results"

_KEY_ENV = {
    LLMProvider.OPENAI: "OPENAI_API_KEY",
    LLMProvider.ANTHROPIC: "ANTHROPIC_API_KEY",
    LLMProvider.DEEPSEEK: "DEEPSEEK_API_KEY",
}


def build_llm(target: str, temperature: float = 0.1) -> LLMService:
    provider_name, _, model = target.partition(":")
    if not model:
        raise SystemExit(f"target must look like provider:model, got {target!r}")
    provider = LLMProvider(provider_name)
    key_env = _KEY_ENV.get(provider)
    api_key = os.environ.get(key_env, "") if key_env else ""
    if key_env and not api_key:
        raise SystemExit(f"{key_env} is not set; cannot run {target}")
    base_url = ""
    if provider == LLMProvider.OLLAMA:
        base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    elif provider == LLMProvider.DEEPSEEK:
        base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    return LLMService(
        LLMConfig(
            provider=provider,
            api_key=api_key,
            model=model,
            fallback_model=model,  # never silently switch to a bigger model mid-eval
            base_url=base_url,
            temperature=temperature,
        )
    )


def _git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
        )
        return out.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", action="append", required=True, help="provider:model")
    ap.add_argument("--ids", help="comma-separated question ids to run (default: all)")
    ap.add_argument("--limit", type=int, help="run only the first N questions")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--sandbox-timeout", type=int, default=30)
    args = ap.parse_args(argv)

    questions = QUESTIONS
    if args.ids:
        wanted = set(args.ids.split(","))
        questions = [q for q in QUESTIONS if q.id in wanted]
    if args.limit:
        questions = questions[: args.limit]

    args.out.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    for target in args.target:
        llm = build_llm(target)
        print(f"== {target}: {len(questions)} questions", flush=True)

        def progress(rec: dict) -> None:
            mark = "ok " if rec["correct"] else "BAD"
            print(f"  {rec['id']} {mark} {rec['failure'] or ''}", flush=True)

        try:
            records = run_eval(
                llm, questions, sandbox_timeout=args.sandbox_timeout, on_result=progress
            )
        except ProviderUnavailable as exc:
            print(f"   SKIPPED {target}: provider kept failing ({str(exc)[:160]})", flush=True)
            failed.append(target)
            continue
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", target)
        path = args.out / f"{safe}__{stamp}.json"
        payload = {
            "meta": {
                "target": target,
                "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "git_sha": _git_sha(),
                "temperature": llm.config.temperature,
                "questions": len(questions),
                "subset": bool(args.ids or args.limit),
            },
            "summary": summarise(records),
            "records": records,
        }
        path.write_text(json.dumps(payload, indent=1) + "\n")
        s = payload["summary"]
        print(
            f"   accuracy {s['accuracy']:.0%}  ({s['correct']}/{s['questions']})  "
            f"cost ${s['cost_usd_total']}  -> {path.relative_to(REPO_ROOT)}",
            flush=True,
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
