# Subscription churn: finding the thresholds that matter

I took part in **IIT Guwahati Strategy Storm 2025** (Dec 2025 - Jan 2026), and this project is
my analysis of its Round 2 case on Blinkit customer retention. It answers two questions: which
customers are at risk, and which flagging rule finds them with the least wasted outreach.

It uses a Python and DuckDB SQL pipeline, a pytest suite that ties the headline figures to
code, and a three-page Power BI dashboard on a star schema.

> **About the data:** the competition organisers gave this dataset to participants for the
> Round 2 case. It has 16,093 customer records and is synthetic: churn jumps at exact cut-offs,
> and some segments churn at exactly 0% or 100%. Spend has no stated currency, so it is reported
> in currency units.

## Key findings

- **Churn moves in steps.** It jumps from 9.8% to 57.5% when billing delay goes from 15 to
  16 days, from 31.6% to 60.1% at the 5th support call, and from 30.5% to 54.4% at month 24
  of tenure.
- **A 10-day billing-delay flag is set too early.** Customers 11-15 days late churn at 9.5%,
  the same as those 0-10 days late (9.8%). Flagging them adds 1,858 false positives.
- **A better rule catches every churner in this dataset with fewer flags.** `delay > 15 days OR usage < 6`
  has 100% recall and flags 1,612 fewer customers than the same rule with a 10-day cut.
- **40% of customers hold 77% of churned spend.** The Critical tier (delay > 15 days and 5+
  support calls) churns at 87.4%.

![Churn by billing delay](docs/figures/billing_delay_cliff.png)

The full test of the initial 10-day rule and the other starting assumptions is in
[docs/rule_audit.md](docs/rule_audit.md).

## Risk tiers

| Tier | Rule (first match wins) | Customers | Churn | Suggested action |
|---|---|---:|---:|---|
| Critical | Delay > 15 days and support calls >= 5 | 6,404 | 87.4% | Immediate human outreach |
| High | Delay > 15 days or usage < 6 of 30 | 4,703 | 43.0% | Targeted retention campaign |
| Watch | Delay 11-15 days | 1,612 | 0.0% | Automated payment reminder |
| Low | Everyone else | 3,374 | 0.0% | Business as usual |

![Precision and recall of each flagging rule](docs/figures/threshold_pr_tradeoff.png)

## Power BI dashboard

Three pages on a star schema, with 20 DAX measures checked against the Python results.

**1. Executive Overview:** how many customers and how much spend sit in each risk tier, and
churn by plan.

![Executive Overview page](docs/figures/dashboard_1_executive_overview.png)

**2. Churn Jump:** where churn steps up with billing delay, tenure and support calls.

![Churn Jump page](docs/figures/dashboard_2_churn_jump.png)

**3. Rules and Targets:** how the flagging rules compare, and which high-spend customers to
contact first.

![Rules and Targets page](docs/figures/dashboard_3_rules_and_targets.png)

To open it, build the tables as shown in [Run it](#run-it), open `powerbi/BlinkitChurn.pbip` in
Power BI Desktop, set the `DataFolder` parameter to your `data\processed` folder, and refresh.
The data model and page layouts are in [docs/powerbi_spec.md](docs/powerbi_spec.md).

## Model check

5-fold cross-validated logistic regression, mean ROC-AUC:

| Model | ROC-AUC |
|---|---:|
| All 10 raw features | 0.908 |
| 4 threshold flags | 0.919 |
| 5 threshold flags | 0.935 |

Simple flags beat the raw features because churn in this file follows step functions. The
thresholds were chosen by looking at the full dataset, so the flag scores are slightly
optimistic. Details are in [docs/model_audit.md](docs/model_audit.md).

## Limitations

- The dataset provided for the case is synthetic. These scores show how well the rules recover the cut-offs
  built into it, not how they would perform on real customers.
- The dataset is a single snapshot, so nothing here shows that changing a customer's billing
  delay or support experience would prevent churn.
- Sex is correlated with churn (54.5% female, 39.1% male). It is reported but deliberately
  left out of the risk tiers.

## Run it

Needs Python 3.12 or newer. The raw file is not redistributed here: place it at
`data/raw/Strategy Storm 2025 - Round 2 dataset - SSDataset.csv`. The build checks its
SHA-256 before doing anything.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\build_tables.py
.\.venv\Scripts\python.exe src\modeling_audit.py
.\.venv\Scripts\python.exe src\run_sql.py
.\.venv\Scripts\python.exe src\make_figures.py
.\.venv\Scripts\python.exe -m pytest -v
```

## Repository layout

| Path | Contents |
|---|---|
| `src/` | Integrity checks, table build, model audit, SQL runner, figures. All thresholds live in `src/config.py` |
| `sql/` | Cohort, rule and risk-tier queries (DuckDB) |
| `tests/` | Data integrity, headline figures and Python/SQL parity |
| `data/processed/` | Aggregate tables (the row-level table is rebuilt locally) |
| `docs/` | Rule audit, model audit, figures, dashboard screenshots and the Power BI guide |
| `powerbi/` | Power BI report (`BlinkitChurn.pbip`), Power Query code, and DAX measures with a PASS/FAIL self-check |
