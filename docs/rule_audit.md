# Rule audit: Blinkit churn case (Strategy Storm 2025, Round 2)

I took part in IIT Guwahati Strategy Storm 2025, and this document backs up my analysis of its
Round 2 case. The first version made a set of claims and used a simple flagging rule. Here I
test each one against the data and replace those that do not hold. Where the two differ, the values
here are the correct ones.

Every figure below is reproduced by `src/build_tables.py` and `src/modeling_audit.py` and
checked in `tests/test_pipeline.py`. Source tables are in `data/processed/` and
`data/processed/audit/`; the model figures are in [`model_audit.md`](model_audit.md).

## 1. Data provenance

| Item | Value |
|---|---|
| File | `data/raw/Strategy Storm 2025 - Round 2 dataset - SSDataset.csv` |
| Origin | Given to participants by the organisers of IIT Guwahati Strategy Storm 2025 for the Round 2 case (Dec 2025 - Jan 2026) |
| Nature | **Synthetic** (see the row-count and churn steps in section 4.2) |
| SHA-256 | `5efb9b8e0dbd560e17486127e6fc6ba9dee7d462ca4c1af0af24986114394f88` |
| Shape | 16,093 rows x 12 columns; 0 nulls; 0 duplicate rows; `UserID` = 1..16,093 |
| Churn | 7,620 churned (47.35%) |
| `TotalExpenditure` | 100-1000 per customer, sum 8,726,765. **No currency is stated: reported as currency units.** |

## 2. Verdict summary

| # | Initial claim | Verdict | Evidence (one line) |
|---|---|---|---|
| 1a | "14,000+ ... customers" | **Nuanced** | The file has 16,093 rows. "14,000+" is a true lower bound but understates the count by 2,093. |
| 1b | "... Blinkit customers" | **Unsupported** | The case dataset the organisers provided is synthetic, so this repo calls its rows "customer records". |
| 2 | "Churn risk peaking at 54% among mid-tenure users" | **Nuanced** | 54% is real (`Tenure > 20`: 54.41%; month 24: 54.44%), but churn steps up at month 23 -> 24 (30.49% -> 54.44%) and then plateaus at 54-57%. It does not peak and decline. |
| 3a | "Billing delays (> 15 days) ... key predictor" | **Confirmed** | The strongest feature on every measure: r = 0.567; standardized LR coefficient 1.96 (rank 1); churn 9.78% at day 15 vs 57.50% at day 16. It is a sharp step at one value, not an "emerging" pattern. |
| 3b | "5-10 support calls ... key predictor" | **Confirmed** | r = 0.308; LR coefficient 1.06 (rank 3). Churn is 31.65% at 4 calls vs 60.10% at 5; 25.08% for 0-4 calls vs 61.19% for 5-10. |
| 4a | "tenure > 20 months" (high-risk profile) | **Confirmed** | n = 11,460, churn 54.41% vs 29.89% for <= 20 months. The sharper boundary is >= 24 (55.97% vs 29.79%). |
| 4b | "engagement scores as low as 56.15" | **Unsupported** | The data has no engagement column and no formula was recorded. No proxy was built (see section 7). |
| 4c | "service usage rate of 8.35" | **Unsupported** | `ServiceUsageRate` is an integer from 1 to 30. Its mean is 15.09 overall, 14.14 among churners and 14.72 among churners with `Tenure > 20`. No pre-specified aggregate gives 8.35, and subgroups were not searched for one. |
| 5a | "Flagging threshold: billing delay > 10 days" | **Unsupported** | Nothing changes at day 10: 0-10 days churn at 9.78%, 11-15 days at 9.50%. The 11-15 day band adds 2,053 flags, 1,858 of them false positives. |
| 5b | "Flagging threshold: usage rate < 20%" | **Confirmed** | `ServiceUsageRate < 6` (< 20% of 30) sits exactly on the usage step (5 -> 6: 60.67% -> 44.23%). Reading it as `<= 6` (20% inclusive) adds the 511 customers at exactly 6, who are already past the step (44.23% churn). |

## 3. Claim 2: tenure "peak" versus step

Churn by tenure month around the boundary (from `sql/cohort_and_risk_queries.sql`, block
`tenure_cliff_window`):

| Tenure (months) | 20 | 21 | 22 | 23 | **24** | 25 | 26 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Churn % | 26.22 | 26.20 | 30.70 | 30.49 | **54.44** | 54.93 | 57.48 |
| Customers | 225 | 229 | 215 | 223 | 270 | 284 | 294 |

The same data under every binning tested (`audit/tenure_binnings.csv`):

| Binning | Churn % by band (highest in bold) | Drop after highest band (pp) |
|---|---|---:|
| 3-bin (20m) | 1-20: 29.89% / 21-40: 52.85% / 41-60: **55.88%** | 0.00 |
| 4-bin (15m) | 1-15: 30.54% / 16-30: 42.64% / 31-45: **57.20%** / 46-60: 55.12% | 2.09 |
| 5-bin (12m) | 1-12: 31.50% / 13-24: 30.46% / 25-36: 55.35% / 37-48: **57.41%** / 49-60: 55.26% | 2.16 |
| 5-bin (cliff-aligned) | 1-11: 31.86% / 12-23: 27.80% / 24-35: 55.42% / 36-47: **57.36%** / 48-60: 55.19% | 2.17 |
| 6-bin (10m) | 1-10: 32.45% / 11-20: 27.26% / 21-30: 48.80% / 31-40: 56.69% / 41-50: **57.28%** / 51-60: 54.49% | 2.80 |
| split <= 20 / > 20 | 1-20: 29.89% / 21-60: **54.41%** | 0.00 |
| split <= 23 / >= 24 | 1-23: 29.79% / 24-60: **55.97%** | 0.00 |

- **Where the highest band sits depends on the binning:** 41-60, 31-45, 37-48, 36-47 or 41-50.
  The fall after it is at most 2.80 pp, about 2 standard errors at roughly 3,000 customers
  per band. That is within what trying several binnings can produce by chance.
- **No binning shows a mid-tenure peak at 54%.** 54% matches the whole `Tenure > 20`
  population (54.41%) and the first month after the step (54.44%).
- **The 12-month 13-24 band hides the step:** it mixes 11 low-churn months with month 24 and
  averages to 30.46%.

## 4. Claim 3: predictors, step cliffs and interactions

### 4.1 Univariate and linear evidence

| Feature | Pearson r with churn | Standardized LR coefficient (mean +/- sd over 5 folds) | Rank |
|---|---:|---:|---:|
| `BillingDelay` | 0.5668 | 1.9599 +/- 0.0190 | 1 |
| `Sex` = Male | -0.1539 | -1.1121 +/- 0.0193 | 2 |
| `SupportCalls` | 0.3082 | 1.0558 +/- 0.0101 | 3 |
| `Tenure` | 0.1960 | 0.5897 +/- 0.0130 | 4 |
| `ServiceUsageRate` | -0.1026 | -0.5197 +/- 0.0104 | 5 |
| `RecentActivity` | -0.0028 | -0.0136 +/- 0.0072 | 11 of 12 |

5-fold StratifiedKFold (shuffled, seed 42). Scaling is fitted inside the pipeline, so no
fold's test rows leak into its scaler.

| Model | Mean ROC-AUC | SD |
|---|---:|---:|
| Full: 7 numeric + 3 categorical | 0.9076 | 0.0054 |
| 4 cliff flags (delay > 15, support >= 5, usage < 6, tenure >= 24) | 0.9185 | 0.0035 |
| 5 cliff flags (+ delay > 20) | 0.9347 | 0.0059 |
| Risk-tier rank, unfitted (in-sample) | 0.8978 | - |

**Why the AUC is high.** Five 0/1 flags beat the full linear model because churn here is
generated by step functions. The AUC measures how well a model recovers those synthetic
boundaries; it is not an estimate of production accuracy on real customers. The cliff
locations were also read off the full dataset, so threshold selection sits outside the
cross-validation loop. That optimism is small (thousands of rows sit on each side of every boundary), but
the flag-model AUCs are not strictly out-of-sample.

### 4.2 Step cliffs (`audit/largest_steps.csv`)

`z` is the two-proportion z statistic for the step between adjacent values.

| Column | Step | Churn % before -> after | Step (pp) | z | Rows before -> after | Next-largest abs z |
|---|---|---|---:|---:|---|---:|
| `BillingDelay` | 15 -> 16 | 9.78 -> 57.50 | +47.72 | 15.30 | 409 -> 593 | 7.48 (20 -> 21) |
| `SupportCalls` | 4 -> 5 | 31.65 -> 60.10 | +28.45 | 15.43 | 1,305 -> 1,679 | 4.62 (3 -> 4) |
| `ServiceUsageRate` | 5 -> 6 | 60.67 -> 44.23 | -16.44 | -5.47 | 600 -> 511 | 3.85 (2 -> 3) |
| `Tenure` | 23 -> 24 | 30.49 -> 54.44 | +23.95 | 5.34 | 223 -> 270 | 2.38 |
| `CustomerAge` | 42 -> 43 | 38.78 -> 49.35 | +10.57 | 2.75 | 361 -> 308 | 2.57 |
| `RecentActivity` | 11 -> 12 | 43.70 -> 50.29 | +6.58 | 2.14 | 524 -> 525 | 1.96 |

- **Four sharp cliffs:** delay 15 -> 16, support 4 -> 5, usage 5 -> 6 and tenure 23 -> 24.
- **A clear second delay step at 20 -> 21:** 60.74% -> 79.78%, z = 7.48.
- **Smaller steps worth noting:** support 3 -> 4 (z = 4.62) and usage 2 -> 3 (z = -3.85).
- **Age and `RecentActivity` are noise:** with 29-47 adjacent comparisons per column, |z|
  near 2-3 is what noise produces.
- **Row density jumps at the same boundaries:** delay 409 -> 593 at day 16 and 568 -> 712
  at day 21; support 1,305 -> 1,679 at 5 calls; usage 600 -> 511 at 6; tenure 223 -> 270 at
  month 24. Real behavioural data rarely moves row counts and churn rates at the same
  integer.

![Billing-delay cliff](figures/billing_delay_cliff.png)

### 4.3 Interaction audit

Churn % by delay band x support band x usage (`interaction_matrix.csv`):

| Delay band | Support 0-4, usage >= 6 | Support 0-4, usage < 6 | Support 5-10, usage >= 6 | Support 5-10, usage < 6 |
|---|---:|---:|---:|---:|
| 0-10d | 0.0% (1,567) | 27.0% (367) | 0.0% (1,807) | 57.3% (562) |
| 11-15d | 0.0% (725) | 23.9% (176) | 0.0% (887) | 57.7% (265) |
| 16-20d | **0.0% (691)** | 22.2% (180) | 81.0% (1,632) | 90.6% (372) |
| 21-30d | 53.5% (2,024) | 64.6% (438) | 88.6% (3,646) | 93.8% (754) |

![Interaction heatmap](figures/interaction_heatmap.png)

Exact all-or-nothing cells (`audit/grid_cells.csv`, `audit/grid_summary.csv`):

| Cell | Customers | Churned |
|---|---:|---:|
| `BillingDelay <= 15 AND ServiceUsageRate >= 6` | 4,986 | 0 (0.00%) |
| `BillingDelay 16-20 AND SupportCalls <= 4 AND ServiceUsageRate >= 6` | 691 | 0 (0.00%) |
| `BillingDelay 16-20 AND SupportCalls 5-10 AND Tenure >= 24` | 1,584 | 1,584 (100.00%) |
| `BillingDelay > 15 AND SupportCalls >= 5 AND Tenure >= 24` (Critical, tenure >= 24) | 4,825 | 4,825 (100.00%) |

Crossing delay band x support band (0-4 / 5-10) x usage (< 6 / >= 6) x tenure (1-23 / 24-60):
- **4 delay bands** (0-10, 11-15, 16-20, 21-30): 32 cells, of which **15 are all-or-nothing**
  (11 at 0%, 4 at 100%).
- **3 delay bands** (0-15, 16-20, 21-30): 24 cells, of which **11 are all-or-nothing**
  (7 at 0%, 4 at 100%).
- Either way the all-or-nothing cells hold **10,812 rows (67.18%)**.

## 5. Claim 5: threshold evaluation

All rules evaluated against `Churn` on all 16,093 rows (`threshold_summary.csv`).
Spend is in currency units.

| Rule | Flagged | Flagged % | TP | FP | FN | Precision % | Recall % | F1 | Accuracy % | Spend flagged | Churned spend captured |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `BillingDelay > 10 AND ServiceUsageRate < 6` | 2,185 | 13.58 | 1,562 | 623 | 6,058 | 71.49 | 20.50 | 0.319 | 58.49 | 1,175,080 | 814,713 |
| `BillingDelay > 10 AND ServiceUsageRate <= 6` | 2,561 | 15.91 | 1,788 | 773 | 5,832 | 69.82 | 23.46 | 0.351 | 58.96 | 1,379,145 | 934,931 |
| `BillingDelay > 10 OR ServiceUsageRate < 6` | 12,719 | 79.03 | 7,620 | 5,099 | 0 | 59.91 | 100.00 | 0.749 | 68.32 | 6,853,536 | 3,958,486 |
| `BillingDelay > 10 OR ServiceUsageRate <= 6` | 12,854 | 79.87 | 7,620 | 5,234 | 0 | 59.28 | 100.00 | 0.744 | 67.48 | 6,930,214 | 3,958,486 |
| `BillingDelay > 10` | 11,790 | 73.26 | 7,199 | 4,591 | 421 | 61.06 | 94.48 | 0.742 | 68.86 | 6,362,771 | 3,749,441 |
| `BillingDelay 11-15` (inside > 10) | 2,053 | 12.76 | 195 | 1,858 | 7,425 | 9.50 | 2.56 | 0.040 | 42.32 | 1,116,369 | 100,645 |
| `Tenure > 20` | 11,460 | 71.21 | 6,235 | 5,225 | 1,385 | 54.41 | 81.82 | 0.654 | 58.93 | 6,233,200 | 3,311,785 |
| `BillingDelay > 15` | 9,737 | 60.50 | 7,004 | 2,733 | 616 | 71.93 | 91.92 | 0.807 | 79.19 | 5,246,402 | 3,648,796 |
| `BillingDelay > 20` | 6,862 | 42.64 | 5,305 | 1,557 | 2,315 | 77.31 | 69.62 | 0.733 | 75.94 | 3,660,523 | 2,710,755 |
| `BillingDelay > 15 OR ServiceUsageRate < 6` | 11,107 | 69.02 | 7,620 | 3,487 | 0 | 68.61 | 100.00 | 0.814 | 78.33 | 5,965,315 | 3,958,486 |
| `BillingDelay > 15 AND SupportCalls >= 5` | 6,404 | 39.79 | 5,598 | 806 | 2,022 | 87.41 | 73.46 | 0.798 | 82.43 | 3,505,737 | 3,034,508 |
| `ServiceUsageRate < 6` | 3,114 | 19.35 | 1,983 | 1,131 | 5,637 | 63.68 | 26.02 | 0.369 | 57.94 | 1,665,845 | 1,023,758 |
| `SupportCalls >= 5` | 9,925 | 61.67 | 6,073 | 3,852 | 1,547 | 61.19 | 79.70 | 0.692 | 66.45 | 5,431,821 | 3,283,989 |
| `Tenure >= 24` | 10,793 | 67.07 | 6,041 | 4,752 | 1,579 | 55.97 | 79.28 | 0.656 | 60.66 | 5,873,860 | 3,225,290 |

- **The initial rule as written (`> 10 AND < 6`)** is precise (71.49%) but misses 6,058 of 7,620
  churners (recall 20.50%).
- **The `OR` version catches every churner** but flags 79.03% of customers.
- **`> 15 OR < 6` also catches every churner** and flags 1,612 fewer customers (69.02%).
  Those 1,612 are the delay 11-15 day, usage >= 6 customers, and none of them churned.
- **`> 10` alone versus `> 15` alone:** the extra 2,053 flags in the 11-15 day band hold 195
  churners and 1,858 false positives. Every one of those 195 churners has usage < 6, so a
  usage rule catches them anyway.

![Threshold trade-off](figures/threshold_pr_tradeoff.png)

## 6. Operational risk rubric

Tiers are checked top-down and each customer lands in exactly one. They use only the
pre-specified cliffs, never `Sex`, and no cut point is fitted to the data.

| Tier | Rule | Customers (%) | Churn % | Spend (% of total) | Churned spend (% of all churned spend) | Action |
|---|---|---:|---:|---:|---:|---|
| Critical | `BillingDelay > 15 AND SupportCalls >= 5` | 6,404 (39.79%) | 87.41 | 3,505,737 (40.17%) | 3,034,508 (76.66%) | Immediate human outreach: resolve billing, senior support, retention offer |
| High | Not Critical, and `BillingDelay > 15 OR ServiceUsageRate < 6` | 4,703 (29.22%) | 42.99 | 2,459,578 (28.18%) | 923,978 (23.34%) | Targeted retention: billing follow-up or usage re-activation |
| Watch | `BillingDelay 11-15` with usage >= 6 | 1,612 (10.02%) | 0.00 | 888,221 (10.18%) | 0 | Automated payment reminder only; no discount spend |
| Low | Everyone else (delay <= 10, usage >= 6) | 3,374 (20.97%) | 0.00 | 1,873,229 (21.47%) | 0 | Business as usual |

Critical + High = `BillingDelay > 15 OR ServiceUsageRate < 6`: 100% recall at 69.02% of
customers. Spend at risk (Critical + High) is 5,965,315 currency units.

Inside each tier (`audit/tier_subsegments.csv`):
- **Critical with `Tenure >= 24`:** 4,825 / 4,825 churned (100%). Critical with
  `Tenure <= 23`: 773 / 1,579 (48.95%).
- **High includes a 691-row cell with 0.00% churn:** `Delay 16-20 AND Support <= 4 AND
  Usage >= 6`. These customers are in High only because delay > 15. The rest of High churns
  at 22.22% (delay 16-20, support <= 4, usage < 6; 180 rows), 55.48% (delay 21-30, support
  <= 4; 2,462 rows) and 44.96% (delay <= 15, usage < 6; 1,370 rows).
- **Watch and Low have zero churners** in this dataset. Watch exists to catch payment drift
  early, not to fund retention offers.

**Why tiers beat a single `> 10 days` rule:**
- **The single rule spends evenly where risk isn't even.** `> 10 days` treats 11,790
  customers the same, including 2,053 in the flat 11-15 day band where churn is 9.50%.
- **The tiers route effort by risk:** the expensive action goes to Critical (87.41%
  precision, 76.66% of churned spend), a cheaper campaign to High, and only a free automated
  reminder to Watch.
- **The tiers also catch more churners:** the 421 churners that `> 10 days` misses (all with
  delay <= 10 and usage < 6) land in High.

## 7. What was deliberately not built

- **No engagement composite.** `RecentActivity`, the only other candidate input, has no
  documented direction (days since last activity, or active days in the last 30?). Its
  correlation with churn is -0.0028 and its band churn rates stay between 46.62% and 48.10%.
  Any index built on it would be a guess, and tuning one to land on 56.15 would be
  back-fitting.
- **Usage uses only `usage_pct`:** `ServiceUsageRate / 30 * 100` (mean 50.31), as a
  rescaling of the raw column.
- **No subgroup search for 8.35 or 56.15.** Searching subgroups until a number matches is
  p-hacking. Both stay Unsupported.

## 8. Other findings

- **Sex gap:** Female 54.54% (n = 8,587) vs Male 39.13% (n = 7,506). `Sex_Male` has the
  second-largest LR coefficient. Sex is a protected attribute, so it is reported but kept
  out of the rubric.
- **Contract:** Monthly 51.23%, Annual 46.73%, Quarterly 44.03%. Plan type barely matters
  (46.26%-47.91%).
- **Age:** 18-45 sits at 43.90%-44.54%, then 48.66% at 46-55 and 54.02% at 56-65. This is a
  gradient, not a single-age cliff (largest single-age step z = 2.75).
- **Spend:** churn falls from 52.74% (100-249) to 42.00% (750-1000 currency units).
- **Near-uniform categories:** plan (5,335-5,402 customers per level) and contract
  (5,236-5,456) are close to uniform. Together with exact 0%/100% cells and row-count jumps
  at the churn cliffs, that is typical of rule-based synthetic generators.
