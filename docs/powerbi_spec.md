# Power BI guide: `powerbi/BlinkitChurn.pbip` (TMDL + PBIR)

How the report is built by hand in Power BI Desktop: its data model, its measures with the
values they must reproduce, and its three pages.

Data: IIT Guwahati Strategy Storm 2025, Round 2 case dataset. It is synthetic.
`TotalExpenditure` is in unspecified **currency units**: no currency symbol anywhere in the
report.

## 0. Before the first refresh (required after every fresh clone)

`data/processed/fact_customers.csv` is git-ignored because it contains every raw row. The
model cannot refresh until you rebuild it locally:

1. Place the competition file at
   `data/raw/Strategy Storm 2025 - Round 2 dataset - SSDataset.csv` (exact name).
2. `python -m venv .venv` then `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`
3. `.\.venv\Scripts\python.exe src\build_tables.py`. This verifies the SHA-256
   (`5efb9b8e...4f88`) before writing anything, and stops on any mismatch.
4. Optional: `.\.venv\Scripts\python.exe -m pytest -v`. All tests must pass.
   On macOS or Linux, use `.venv/bin/python` and forward slashes in steps 2 to 4.
5. In Power BI Desktop (Windows only), open `powerbi/BlinkitChurn.pbip`. Go to Home > Transform
   data > Edit parameters, set `DataFolder` to the full path of your `data\processed` folder,
   then click Refresh. The charts stay empty until this is done.

Desktop settings: save as a Power BI Project (`.pbip`), with the semantic model in TMDL and
the report in PBIR. If your Desktop build still lists these under Options > Preview
features, turn them on. `.pbi/cache.abf` and `.pbi/localSettings.json` are git-ignored.

Expected project layout (Desktop generates these files; do not hand-write GUIDs or lineage tags):

```
powerbi/
  BlinkitChurn.pbip
  BlinkitChurn.SemanticModel/
    definition.pbism
    definition/
      database.tmdl  model.tmdl  relationships.tmdl  expressions.tmdl
      tables/  fact_customers.tmdl  dim_plan.tmdl  dim_risk_tier.tmdl
               threshold_summary.tmdl  interaction_matrix.tmdl  _Measures.tmdl
    .pbi/      (localSettings.json, cache.abf: git-ignored)
  BlinkitChurn.Report/
    definition.pbir
    definition/  report.json  pages/...
```

## 1. Parameter and Power Query sources

`expressions.tmdl` holds one text parameter, so no user-specific path is baked into the tables:

```
expression DataFolder = "C:\dev\Blinkit Churn\data\processed" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]
```

Every table reads its CSV the same way (UTF-8, comma-delimited, header row):

```
let
    Source   = Csv.Document(File.Contents(DataFolder & "\fact_customers.csv"),
                            [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed    = Table.TransformColumnTypes(Promoted, { ... see section 2 ... })
in
    Typed
```

## 2. Tables (Import mode)

| Table | Source file | Rows | Grain / key | Role |
|---|---|---:|---|---|
| `fact_customers` | `fact_customers.csv` | 16,093 | one row per `UserID` | Fact |
| `dim_plan` | `dim_plan.csv` | 9 | `plan_key` (PlanType x AgreementDuration) | Dimension |
| `dim_risk_tier` | `audit/risk_tier_summary.csv`, keeping only `risk_tier`, `risk_tier_rank`, `definition`, `recommended_action` | 4 | `risk_tier` | Dimension |
| `threshold_summary` | `threshold_summary.csv` | 14 | `rule_id` | Disconnected, pre-aggregated |
| `interaction_matrix` | `interaction_matrix.csv` | 16 | delay x support x usage cell | Disconnected, pre-aggregated |

Column types for `fact_customers`:
- **Whole number:** `UserID`, `plan_key`, `CustomerAge`, `Tenure`, `ServiceUsageRate`,
  `SupportCalls`, `BillingDelay`, `TotalExpenditure`, `RecentActivity`, `Churn`,
  `spend_decile`, `low_usage_flag`, `risk_tier_rank`, every `rule_*` column (0/1).
- **Decimal:** `usage_pct`.
- **Text:** `Sex`, `tenure_band`, `tenure_cliff_band`, `delay_band`, `support_band`,
  `age_band`, `spend_band`, `risk_tier`, `risk_tier_reason`.

Modelling settings:
- **Sort by column:** `dim_risk_tier[risk_tier]` by `risk_tier_rank`, and
  `dim_plan[plan_label]` by `plan_key`. The band labels already sort correctly as text.
- **Optional tidy-up, not applied in the saved report:** set "Don't summarize" on the
  whole-number columns except `TotalExpenditure` and `Churn`, and hide `rule_*`,
  `low_usage_flag` and `risk_tier_rank` from report view.
- **Keep the bands as built.** Do not create bands in DAX or Power Query: they are defined
  once, in `src/config.py`. `tenure_band` deliberately keeps month 24 out of the 12-23 band.

## 3. Relationships (star schema)

| From (many) | To (one) | Cardinality | Cross-filter | Active |
|---|---|---|---|---|
| `fact_customers[plan_key]` | `dim_plan[plan_key]` | *:1 | Single (dim -> fact) | Yes |
| `fact_customers[risk_tier]` | `dim_risk_tier[risk_tier]` | *:1 | Single (dim -> fact) | Yes |

`threshold_summary` and `interaction_matrix` stay unrelated. They are already aggregated,
and joining them to the fact table would double-count.

## 4. DAX measures (`_Measures` table)

Expected values are the unfiltered totals, generated by `src/build_tables.py` in
`data/processed/audit/kpi_checksums.csv`. After every refresh, run
`powerbi/measures_and_checks.dax` in DAX query view: every row must say PASS.

The Format column is the suggested display format. In the saved report only `Churn Rate %` has a
percentage format, because it is the only percentage measure shown on a page; the others return
fractions such as 0.5441.

| # | Measure | DAX | Format | Expected |
|---:|---|---|---|---:|
| 1 | Customers | `COUNTROWS ( fact_customers )` | `#,0` | 16,093 |
| 2 | Churned Customers | `SUM ( fact_customers[Churn] )` | `#,0` | 7,620 |
| 3 | Churn Rate % | `DIVIDE ( [Churned Customers], [Customers] )` | `0.00%` | 47.35% |
| 4 | Total Spend | `SUM ( fact_customers[TotalExpenditure] )` | `#,0.00` | 8,726,765.00 |
| 5 | Churned Spend | `CALCULATE ( [Total Spend], fact_customers[Churn] = 1 )` | `#,0.00` | 3,958,486.00 |
| 6 | Avg Usage % | `AVERAGE ( fact_customers[usage_pct] )` | `0.00` | 50.31 |
| 7 | Tenure > 20 Churn Rate % | `CALCULATE ( [Churn Rate %], fact_customers[Tenure] > 20 )` | `0.00%` | 54.41% |
| 8 | Female Churn Rate % | `CALCULATE ( [Churn Rate %], fact_customers[Sex] = "Female" )` | `0.00%` | 54.54% |
| 9 | Male Churn Rate % | `CALCULATE ( [Churn Rate %], fact_customers[Sex] = "Male" )` | `0.00%` | 39.13% |
| 10 | Critical Customers | `CALCULATE ( [Customers], fact_customers[risk_tier] = "Critical" )` | `#,0` | 6,404 |
| 11 | Critical Churn Rate % | `CALCULATE ( [Churn Rate %], fact_customers[risk_tier] = "Critical" )` | `0.00%` | 87.41% |
| 12 | Critical Churned Spend | `CALCULATE ( [Churned Spend], fact_customers[risk_tier] = "Critical" )` | `#,0.00` | 3,034,508.00 |
| 13 | At-Risk Customers | `CALCULATE ( [Customers], fact_customers[risk_tier] IN { "Critical", "High" } )` | `#,0` | 11,107 |
| 14 | Spend at Risk | `CALCULATE ( [Total Spend], fact_customers[risk_tier] IN { "Critical", "High" } )` | `#,0.00` | 5,965,315.00 |
| 15 | At-Risk Churn Recall % | `DIVIDE ( CALCULATE ( [Churned Customers], fact_customers[risk_tier] IN { "Critical", "High" } ), [Churned Customers] )` | `0.00%` | 100.00% |
| 16 | Delay 11-15 False Positives | `CALCULATE ( [Customers], fact_customers[delay_band] = "11-15d", fact_customers[Churn] = 0 )` | `#,0` | 1,858 |
| 17 | Initial Rule Precision % | `DIVIDE ( CALCULATE ( [Churned Customers], fact_customers[rule_d10_and_u_lt6] = 1 ), CALCULATE ( [Customers], fact_customers[rule_d10_and_u_lt6] = 1 ) )` | `0.00%` | 71.49% |
| 18 | Initial Rule Recall % | `DIVIDE ( CALCULATE ( [Churned Customers], fact_customers[rule_d10_and_u_lt6] = 1 ), [Churned Customers] )` | `0.00%` | 20.50% |
| 19 | Delay > 10 Precision % | `DIVIDE ( CALCULATE ( [Churned Customers], fact_customers[rule_d_gt10] = 1 ), CALCULATE ( [Customers], fact_customers[rule_d_gt10] = 1 ) )` | `0.00%` | 61.06% |
| 20 | Delay > 15 Precision % | `DIVIDE ( CALCULATE ( [Churned Customers], fact_customers[rule_d_gt15] = 1 ), CALCULATE ( [Customers], fact_customers[rule_d_gt15] = 1 ) )` | `0.00%` | 71.93% |

Extra reconciliation points for pages 2 and 3:

| Check | Expected | Source |
|---|---:|---|
| `[Churn Rate %]` at `BillingDelay` = 15 / 16 | 9.78% / 57.50% | `audit/step_profile.csv` |
| `[Churn Rate %]` at `Tenure` = 23 / 24 | 30.49% / 54.44% | `audit/step_profile.csv` |
| `[Customers]` at `BillingDelay` = 15 / 16 | 409 / 593 | `audit/step_profile.csv` |
| `[At-Risk Customers]` with `spend_decile` = 1 | 1,072 | SQL block `spend_decile_risk` |
| `[Critical Customers]` with `spend_decile` = 1 | 623 | SQL block `spend_decile_risk` |

The measures fall into four groups, noted in each measure's description: **Core** (1-6),
**Segments** (7-9), **Risk tiers** (10-15) and **Rules** (16-20).

## 5. Report pages (PBIR)

Every page is 1280 x 720 and uses the default Power BI theme.
- **Axes:** one y-axis per visual; never use a secondary axis.
- **Provenance footer on every page (text box):** "Source: IIT Guwahati
  Strategy Storm 2025, Round 2 case dataset. Spend in currency units."
- **Slicers:** one row at the top of pages 1 and 2, never inside a visual.

### Page 1: Executive Overview

![Executive Overview page](figures/dashboard_1_executive_overview.png)

| Visual | Fields |
|---|---|
| 3 dropdown slicers | `dim_plan[PlanType]`, `dim_plan[AgreementDuration]`, `fact_customers[age_band]` |
| Card | `[Customers]`, `[Churn Rate %]`, `[Total Spend]`, `[Spend at Risk]`, `[Critical Churned Spend]` |
| Bar chart | `[Customers]` by `dim_risk_tier[risk_tier]`, Critical to Low, with data labels |
| Bar chart | `[Total Spend]` by `dim_risk_tier[risk_tier]`, Critical to Low, with data labels |
| Matrix | `dim_plan[plan_label]` by `[Customers]` and `[Churn Rate %]` |

`[Spend at Risk]` is the **spend held by Critical + High customers**. It is not a forecast of
lost future revenue. The card shows rounded numbers; the exact values are in section 4.

### Page 2: Churn Jump

![Churn Jump page](figures/dashboard_2_churn_jump.png)

| Visual | Fields |
|---|---|
| 2 dropdown slicers | `fact_customers[tenure_cliff_band]`, `fact_customers[Sex]` |
| Column chart | `[Churn Rate %]` by `BillingDelay` (0-30) |
| Column chart | `[Churn Rate %]` by `Tenure` (1-60) |
| Column chart | `[Churn Rate %]` by `SupportCalls` (0-10) |
| Matrix heatmap | `interaction_matrix`: rows `delay_band`; columns `support_band`, then `usage_group`; value `churn_rate_pct` with a background colour scale; subtotals off |

The heatmap uses the pre-aggregated `interaction_matrix`, so it does not respond to the page
slicers, and its title says so. For a slicer-aware version, build the same matrix from
`fact_customers[delay_band]`, `[support_band]` and `[low_usage_flag]` with `[Churn Rate %]`.
The exact 0% and 100% cells are covered in [rule_audit.md](rule_audit.md), section 4.3.

### Page 3: Rules and Targets

![Rules and Targets page](figures/dashboard_3_rules_and_targets.png)

| Visual | Fields |
|---|---|
| Scatter | `threshold_summary`: x = `recall`, y = `precision`, legend = `family`, details = `rule` |
| Bar chart | `threshold_summary[flagged_pct]` by `rule`, highest first, with data labels |
| Table | `fact_customers`: `UserID`, `risk_tier`, `risk_tier_reason`, `TotalExpenditure`, `BillingDelay`, `SupportCalls`, `ServiceUsageRate`, `Tenure` |

- **Table filters:** `risk_tier` is Critical or High, and `spend_decile` = 1 (1,072 customers).
- **Table sort:** `risk_tier`, then `TotalExpenditure` from high to low (Shift+click the second
  header). The top of the list should match the SQL block `retention_target_list`.
- **`Churn` is left out of the table.** It is the outcome being predicted; in a real deployment
  it would not be known when the list is built. The SQL block shows it only as an audit column.

## 6. Final checks

- [x] Every row of `powerbi/measures_and_checks.dax` says PASS: all 20 measures in section 4
      and the extra reconciliation points.
- [x] No visual uses a secondary y-axis; no currency symbol appears anywhere.
- [x] Every page carries the provenance footer.
- [x] Git ignores `.pbix`, `.pbi/cache.abf`, `.pbi/localSettings.json` and
      `fact_customers.csv`, so the row-level data is never committed.
