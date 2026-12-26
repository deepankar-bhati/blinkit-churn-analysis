# CLAUDE.md: Blinkit Churn audit repo

Reproducible, audit-grade analysis of a churn case-competition dataset, plus a Power BI
report and its guide. Goal: every number in `docs/` traces to code in `src/` and a check in `tests/`.

## Data provenance (state this precisely, everywhere)
- File: `data/raw/Strategy Storm 2025 - Round 2 dataset - SSDataset.csv` (16,093 rows x 12 cols).
- Source: IIT Guwahati Strategy Storm 2025, Round 2 case dataset (Dec 2025 - Jan 2026), given to
  participants by the organisers. That it is synthetic is this project's finding from the data.
- The repo author took part in the competition (Dec 2025 - Jan 2026). The README and
  `docs/rule_audit.md` say so in their first sentence: keep it there.
- Source line for charts and every dashboard page, word for word: `Source: IIT Guwahati Strategy
  Storm 2025, Round 2 case dataset.` Charts add `n = 16,093.`; the dashboard adds `Spend in
  currency units.` Add nothing else to it. The README and the docs lead with the competition and
  also say the data is synthetic.
- It is **synthetic.** Call the rows "customer records", never "Blinkit customers".
- `TotalExpenditure` (100-1000, sum 8,726,765) has no stated currency: always label it
  `currency units`. Never add a currency symbol.
- `RecentActivity` has no documented direction and r = -0.0028 with churn: do not use it as
  an engagement signal.

## Non-negotiable rules
1. **Context hygiene:** never read raw CSV rows into context (`cat`, `head`, `Get-Content`,
   printing DataFrames). Inspect only through scripts that print hashes, schemas, aggregates.
2. **Never modify anything in `data/raw/`.** The SHA-256 below must always verify.
3. **No p-hacking:** never fabricate, drop or resample rows, and never back-fit formula weights
   or search subgroups to reproduce the initial figures (`56.15` engagement score, `8.35`
   usage rate). The values computed in this repo are the correct ones; unsupported claims
   stay labelled Unsupported.
4. Thresholds and bands live only in `src/config.py`; no hard-coded cut points elsewhere
   (SQL mirrors config and is checked by parity tests).
5. Never commit or push: the user commits manually. Do not add or edit `.pbip` files.
6. Keep this file under 200 lines.

## Layout
```
src/config.py           paths, SHA-256, thresholds, bands, rule definitions
src/build_tables.py     integrity checks -> derived columns -> data/processed/*.csv
src/modeling_audit.py   5-fold stratified logistic regression audit -> audit/lr_*.csv, docs/model_audit.md
src/run_sql.py          runs named blocks of sql/cohort_and_risk_queries.sql via duckdb
src/make_figures.py     docs/figures/*.png from processed tables
tests/test_pipeline.py  integrity, checksum-target, export and SQL-parity tests
docs/rule_audit.md        each initial claim tested against the data
docs/powerbi_spec.md    star schema, DAX measures with expected values, page layouts
```
`data/processed/fact_customers.csv` is git-ignored (it holds every raw row); `dim_plan.csv`,
`threshold_summary.csv`, `interaction_matrix.csv` and `audit/*.csv` are aggregate and tracked.

## Commands (PowerShell, repo root)
```
python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\build_tables.py
.\.venv\Scripts\python.exe src\modeling_audit.py
.\.venv\Scripts\python.exe src\run_sql.py
.\.venv\Scripts\python.exe src\make_figures.py
.\.venv\Scripts\python.exe -m pytest -v
```
Run `build_tables.py` before `run_sql.py`, `make_figures.py` and `pytest` (they read its outputs).

## Checksum targets (all enforced in tests/test_pipeline.py)
| Check | Target |
|---|---|
| Raw SHA-256 | `5efb9b8e0dbd560e17486127e6fc6ba9dee7d462ca4c1af0af24986114394f88` |
| Shape / nulls / dupes | 16,093 x 12 / 0 / 0; `UserID` = 1..16,093 |
| Churned | 7,620 (47.35%) |
| `Tenure > 20` | n = 11,460, churn 54.41% |
| `BillingDelay` 11-15 | n = 2,053, churn 9.50%, false positives 1,858 |
| `BillingDelay > 15 AND SupportCalls >= 5` (Critical) | flagged 6,404; churned spend 3,034,508 |
| `BillingDelay <= 15 AND ServiceUsageRate >= 6` | n = 4,986, churn 0 |
| `Delay 16-20 AND Support <= 4 AND Usage >= 6` | n = 691, churn 0 |
| `Delay 16-20 AND Support 5-10 AND Tenure >= 24` | 1,584 / 1,584 churned |
| `Critical AND Tenure >= 24` | 4,825 / 4,825 churned |
| `BillingDelay > 15 OR ServiceUsageRate < 6` | recall 100% |
| Sex | Female 54.54%, Male 39.13% |

## Derived fields (definitions in src/config.py)
- Bands: `tenure_band` (1-11, 12-23, 24-35, 36-47, 48-60: month 24 never shares a band with 23),
  `tenure_cliff_band` (1-23 / 24-60), `delay_band` (0-10d, 11-15d, 16-20d, 21-30d),
  `support_band` (0-4 / 5-10), `age_band`, `spend_band`; `spend_decile` = NTILE(10) by
  spend desc, ties by `UserID` (matches DuckDB).
- `usage_pct = ServiceUsageRate / 30 * 100`; `low_usage_flag = ServiceUsageRate < 6`.
- No composite engagement index: deliberately not built (see docs/rule_audit.md).
- `risk_tier`, evaluated top-down: Critical (delay > 15 AND support >= 5), High (delay > 15 OR
  usage < 6), Watch (delay 11-15), Low (rest).
