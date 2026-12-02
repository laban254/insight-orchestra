# Evaluation method

Question: *does the natural-language-to-data agent give the right answer, and when it does not, why?*

## What is measured

50 questions over the five demo datasets (`backend/evals/questions.py`):

- 40 answered with pandas over a single dataset, 10 SQL questions that need a join.
- 7 are **trick questions** about a field that does not exist ("total discount" on data with no discount column). The correct behaviour is to say so or ask for clarification. Returning a number is a failure.
- Categories: aggregation, filter, groupby, join, trick.

The agent under test is the real one (`NaturalLanguageQueryAgent` / `DatabaseNLQAgent`), including its prompt, code generation, and the sandbox that runs the code. Nothing is stubbed except, in CI, the LLM itself.

## Ground truth

Hand-written reference code per question (`ground_truth.py`), executed against the same data. No LLM decides what is correct. Answers are reduced to a canonical form (scalar, mapping, table, list) and compared:

- numbers match within `max(0.01, 0.01% of the expected value)`
- mappings match on equal label sets (case-insensitive) with matching values
- tables match as an unordered set of rows

## Failure taxonomy

Every incorrect answer gets exactly one label (`scoring.classify_failure`), and the raw error is kept next to it.

| Label | Meaning |
|---|---|
| `hallucinated_column_or_table` | referenced a column or table that does not exist, or answered a trick question with a value |
| `wrong_aggregation_or_grouping` | ran fine, wrong number, on an aggregation / groupby / join question |
| `wrong_filter` | ran fine, wrong number, on a filter question |
| `correct_code_wrong_formatting` | right up to rounding to 0-2 decimals, a x100 percent/fraction slip, or the right name inside a `{name: value}` mapping. There is no percentage tolerance |
| `runtime_error` | broken code (syntax error, type error) |
| `blocked_or_unsafe_import` | the sandbox refused the code |
| `sandbox_timeout` | killed by the time limit |
| `refused_or_no_answer` | asked for clarification on an answerable question, or produced nothing |
| `provider_error` | the API call itself failed (bad key, no balance, rate limit) |
| `other` | anything else, with the raw error |

**Known limitation.** `wrong_filter` versus `wrong_aggregation_or_grouping` is decided by the question's category, not by inspecting the code. A filter-type question answered with the right filter and the wrong aggregate is still labelled `wrong_filter` (see p08 in the report). Treat the two as "failures on filter-type questions" and "failures on aggregation-type questions".

## Provider errors never count as model failures

If a provider returns an authentication, billing or connection error three times in a row, the run aborts and writes **no** result file. A key typo must not show up as "0% accuracy".

## Running

```bash
make eval EVAL_TARGETS='openai:gpt-4o-mini ollama:qwen2.5:1.5b'
make eval-report          # rebuilds REPORT.md from docs/evals/results/
```

CI runs the harness against a mock LLM (`tests/evals`): it proves the scoring, taxonomy and abort logic, not any model's quality.

If a scoring rule changes, `python -m evals.rescore docs/evals/results/<file>.json` relabels saved failures without calling the model again. It never changes which answers are correct.

## Caveats

One run per model at temperature 0.1, 50 questions: differences of a few points are noise. Cost is the agent's own estimate from token counts. Local-model results (`ollama:*`) say nothing about cloud models.
