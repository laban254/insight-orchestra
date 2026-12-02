# Evidence for labelling

Score each hypothesis in `labels.csv` from 0.0 to 1.0 using the rubric below, judging only
from the statistics shown for its dataset. Leave the judge's scores alone: they are kept
elsewhere so your labels stay independent.

## Rubric (v1)

**my_confidence**: how strongly do the statistics support the claim exactly as written?

- **0.2**: Mostly unsupported. The statistics are silent on the claim, point the other way, or the numbers quoted in the claim do not appear in them.
- **0.5**: Partly supported. The statistics lean the claimed way but weakly (small effect, small group, wide spread), or the claim goes beyond them (a cause inferred from a correlation).
- **0.8**: Directly supported. The named column(s), the direction and roughly the size of the effect all appear in the statistics (for example |r| above 0.5, or a clear gap between group means on a reasonable sample), and the claim does not overreach.

**my_business_value**: if true, how much would it change a decision someone can take?

- **0.2**: Trivial or not actionable. Describes the data (an ID column, a restated total) or nobody could change a decision because of it.
- **0.5**: Useful context. It informs a decision, but indirectly, with small stakes, or with no obvious owner or next step.
- **0.8**: Directly actionable on a core lever (revenue, cost, churn, retention, quality) with a clear action someone could take this quarter.

## Statistics: customers

```
Numeric statistics:
       customer_id  lifetime_value  total_purchases  avg_order_value  last_purchase_days_ago
count       800.00          800.00           800.00           800.00                  800.00
mean        400.50          500.43            24.44           257.82                  180.66
std         231.08          499.75            13.99           138.30                  106.44
min           1.00            2.32             1.00            20.06                    0.00
25%         200.75          132.49            13.00           147.01                   88.00
50%         400.50          345.24            24.00           256.45                  174.00
75%         600.25          692.60            36.00           379.37                  277.00
max         800.00         3091.10            49.00           499.21                  364.00

Strong correlations (|r| > 0.3):
  customer_id ↔ customer_id: r=1.00 (positive)

Time coverage:
  signup_date: 2021-01-01 to 2021-02-03 (33 days, 800 distinct values)

Categorical distributions:
  country: {'USA': 170, 'Australia': 166, 'Germany': 164, 'UK': 154}
  customer_segment: {'Standard': 412, 'Budget': 232, 'Premium': 156}
```

## Statistics: employees

```
Numeric statistics:
       employee_id     salary  performance_score  years_tenure
count       500.00     500.00             500.00        500.00
mean        250.50   92065.11               3.05          4.49
std         144.48   32155.49               1.15          2.91
min           1.00   40055.00               1.00          0.00
25%         125.75   63773.25               2.06          2.00
50%         250.50   90482.50               3.10          4.50
75%         375.25  119761.75               4.03          7.00
max         500.00  149779.00               5.00          9.00

Strong correlations (|r| > 0.3):
  employee_id ↔ employee_id: r=1.00 (positive)

Time coverage:
  hire_date: 2015-01-01 to 2016-05-14 (499 days, 500 distinct values)

Categorical distributions:
  department: {'HR': 112, 'Engineering': 109, 'Sales': 95, 'Finance': 93}
```

## Statistics: movies

```
Numeric statistics:
       movie_id  release_year  runtime_minutes  imdb_rating  imdb_votes  budget_million  box_office_million
count    600.00        600.00           600.00       600.00      600.00          600.00              600.00
mean     300.50       2009.34           128.62         5.05   243483.69           50.62              103.32
std      173.35          8.80            28.85         2.32   147934.30           51.96              100.67
min        1.00       1995.00            80.00         1.00     3291.00            0.00                0.00
25%      150.75       2001.00           104.75         2.98   115382.50           13.68               31.70
50%      300.50       2010.00           128.00         5.20   232346.50           35.40               74.75
75%      450.25       2017.00           152.25         7.00   385104.50           70.12              145.35
max      600.00       2023.00           179.00         9.00   498785.00          407.90              769.30

Strong correlations (|r| > 0.3):
  movie_id ↔ movie_id: r=1.00 (positive)

Categorical distributions:
  genre: {'Sci-Fi': 111, 'Action': 106, 'Drama': 101, 'Thriller': 95}
```

## Statistics: sales

```
Numeric statistics:
       quantity  unit_price  customer_satisfaction   revenue      cost
count   1000.00     1000.00                1000.00   1000.00   1000.00
mean      25.61      255.41                   3.67   6593.15   3630.42
std       14.20      141.87                   1.09   5620.54   3175.74
min        1.00       10.01                   1.00     25.20     17.33
25%       14.00      133.76                   3.00   1885.93    992.65
50%       25.00      256.94                   4.00   5032.32   2756.97
75%       38.00      378.06                   4.00  10114.43   5733.70
max       49.00      499.46                   5.00  23552.64  14665.79

Strong correlations (|r| > 0.3):
  revenue ↔ cost: r=0.97 (positive)
  quantity ↔ revenue: r=0.68 (positive)
  unit_price ↔ revenue: r=0.66 (positive)
  quantity ↔ cost: r=0.66 (positive)
  unit_price ↔ cost: r=0.65 (positive)
  quantity ↔ quantity: r=1.00 (positive)

Time coverage:
  date: 2023-01-01 to 2025-09-26 (999 days, 1000 distinct values)

Categorical distributions:
  region: {'West': 280, 'North': 258, 'East': 232, 'South': 230}
  product: {'Widget A': 267, 'Widget B': 263, 'Gadget X': 259, 'Gadget Y': 211}
  sales_rep: {'Rep_15': 59, 'Rep_18': 59, 'Rep_2': 59, 'Rep_13': 58}
```

## Statistics: weather

```
Numeric statistics:
       temperature_celsius  humidity_percent  precipitation_mm  wind_speed_kmh  pressure_hpa  cloud_cover_percent
count               365.00            365.00            365.00          365.00        365.00               365.00
mean                 12.47             61.19              5.29           20.01       1014.58                49.03
std                  13.07             16.47              5.31           10.84          8.69                28.96
min                  -9.80             30.20              0.00            0.00       1000.00                 0.00
25%                   1.40             49.00              1.40           11.40       1006.80                24.00
50%                  11.90             62.20              3.70           20.90       1014.70                47.00
75%                  23.30             75.00              7.40           28.20       1022.30                73.00
max                  34.80             89.90             36.70           39.80       1029.80                99.00

Strong correlations (|r| > 0.3):
  temperature_celsius ↔ temperature_celsius: r=1.00 (positive)

Time coverage:
  date: 2024-01-01 to 2024-12-30 (364 days, 365 distinct values)

Categorical distributions:
  city: {'Sydney': 102, 'Tokyo': 96, 'New York': 87, 'London': 80}
```
