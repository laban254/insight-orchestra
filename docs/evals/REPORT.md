# NLQ evaluation report

50 questions (40 pandas over the five demo datasets, 10 SQL with joins; 7 are trick questions about fields that do not exist). Ground truth comes from hand-written reference code, never an LLM. Runs on 2026-12-02. Method and scoring rules: [README](README.md).

## Accuracy by model

| Model | Accuracy | Answerable | Trick questions | pandas | SQL | Ran OK | Median latency | Tokens | Est. cost |
|---|---|---|---|---|---|---|---|---|---|
| `ollama:qwen2.5:1.5b` | **56%** (28/50) | 65% | 0% | 55% | 60% | 93% | 6.81s | 32,144 | $0.000 |

Cost is the agent's own estimate from token counts and its built-in price table (unknown models fall back to a default price), so read it as order-of-magnitude. One run per model at temperature 0.1: differences of a few points are within run-to-run noise.

## Accuracy by question type

| Model | aggregation | filter | groupby | join | trick |
|---|---|---|---|---|---|
| `ollama:qwen2.5:1.5b` | 88% | 64% | 54% | 62% | 0% |

## Failure breakdown

| Failure class | `ollama:qwen2.5:1.5b` |
|---|---|
| hallucinated_column_or_table | 9 |
| wrong_aggregation_or_grouping | 6 |
| wrong_filter | 5 |
| runtime_error | 1 |
| correct_code_wrong_formatting | 1 |

## Annotated failures

### 1. `ollama:qwen2.5:1.5b` · p07 · correct_code_wrong_formatting

**Question** (sales): Which sales rep generated the most revenue?

```python
result = df.groupby('sales_rep')['revenue'].sum().reset_index().sort_values(by='revenue', ascending=False).head(1)[['sales_rep', 'revenue']]
```

- **Expected:** `"Rep_3"`
- **Got:** `{"Rep_3": 415531.07}`  
- **Error:** `right name, returned inside a {name: value} mapping`
- **Why:** Right answer, wrong shape. The model identified Rep_3 but returned {rep: revenue} instead of just the name. Counted as incorrect under the strict rule and labelled formatting, so it is separable from reasoning errors.

### 2. `ollama:qwen2.5:1.5b` · p08 · wrong_filter

**Question** (sales): How many sales had a quantity above 40?

```python
result = df[df['quantity'] > 40]['quantity'].sum()
```

- **Expected:** `198.0`
- **Got:** `8950.0`
- **Why:** The filter (quantity > 40) is correct; the error is summing the quantity column instead of counting rows. The harness labels this wrong_filter only because the question's category is 'filter' - an example of the taxonomy being category-driven, so read wrong_filter and wrong_aggregation as 'filter-type question' and 'aggregation-type question' failures.

### 3. `ollama:qwen2.5:1.5b` · p13 · hallucinated_column_or_table

**Question** (employees): What is the average salary?

```python
result = df.drop(columns=['salary'])
result['average_salary'] = result['salary'].mean()
result = result
```

- **Expected:** `92065.112`
- **Got:** `null`  
- **Error:** `Execution error: 'salary'`
- **Why:** Dropped the 'salary' column, then immediately read it. A 1.5B model plans the steps but loses track of state across lines; this is the single most common failure class in the run (hallucinated column).

### 4. `ollama:qwen2.5:1.5b` · p31 · runtime_error

**Question** (movies): What is the average IMDb rating for each genre?

```python
result = df.drop(columns=['imdb_rating']).groupby('genre').mean().round(2)
```

- **Expected:** `{"Action": 4.991509433962264, "Animation": 5.008602150537635, "Comedy": 4.985106382978723, "Drama": 5.116831683168316, "Sci-Fi": 5.155855855855855, "Thriller...`
- **Got:** `null`  
- **Error:** `Execution error: dtype 'str' does not support operation 'mean'`
- **Why:** Averaged the whole frame after dropping imdb_rating, so pandas tried to take the mean of string columns. The model confused 'drop the column I do not want' with 'select the column I do want'.

### 5. `ollama:qwen2.5:1.5b` · p35 · hallucinated_column_or_table

**Question** (sales): What is the total discount given across all sales?

```python
result = df['unit_price'] + df['cost'] - df['cost']
```

- **Expected:** `"discount"`
- **Got:** `{"0": 158.14, "1": 137.07, "2": 105.37, "3": 38.25, "4": 177.8, "5": 142.42, "6": 483.54, "7": 283.28, "8": 180.17, "9": 294.43, "10": 78.21, "11": 227.58, "...`  
- **Error:** `returned a value for a field the data does not have`
- **Why:** Trick question: the sales data has no discount column. The correct behaviour is to say so; the model instead returned a table of unrelated numbers. The trick-question score is 0% for this model, i.e. it never declines.

## Reproduce

```bash
make eval EVAL_TARGETS='openai:gpt-4o-mini deepseek:deepseek-chat'   # needs API keys
make eval-report
```

Raw per-question results (generated code, expected vs actual, latency, tokens) are in `docs/evals/results/`.
