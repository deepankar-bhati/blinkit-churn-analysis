# Power Query code for the five tables

In Power BI Desktop: Home > Transform data. For each block below: New Source > Blank Query,
rename the query to the heading, open Advanced Editor, paste the block, Done.

Create the parameter first: Manage Parameters > New Parameter, name `DataFolder`, type Text,
current value = the full path of your `data\processed` folder, with no trailing backslash
(for example `C:\dev\Blinkit Churn\data\processed`).

## `fact_customers` (16,093 rows)

```
let
    Source = Csv.Document(File.Contents(DataFolder & "\fact_customers.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Promoted, {
        {"UserID", Int64.Type}, {"plan_key", Int64.Type}, {"CustomerAge", Int64.Type},
        {"Sex", type text}, {"Tenure", Int64.Type}, {"ServiceUsageRate", Int64.Type},
        {"SupportCalls", Int64.Type}, {"BillingDelay", Int64.Type}, {"TotalExpenditure", Int64.Type},
        {"RecentActivity", Int64.Type}, {"Churn", Int64.Type}, {"tenure_band", type text},
        {"tenure_cliff_band", type text}, {"delay_band", type text}, {"support_band", type text},
        {"age_band", type text}, {"spend_band", type text}, {"spend_decile", Int64.Type},
        {"usage_pct", type number}, {"low_usage_flag", Int64.Type}, {"risk_tier", type text},
        {"risk_tier_rank", Int64.Type}, {"risk_tier_reason", type text}, {"rule_d10_and_u_lt6", Int64.Type},
        {"rule_d10_and_u_le6", Int64.Type}, {"rule_d10_or_u_lt6", Int64.Type}, {"rule_d10_or_u_le6", Int64.Type},
        {"rule_d_gt10", Int64.Type}, {"rule_d_11_15", Int64.Type}, {"rule_t_gt20", Int64.Type},
        {"rule_d_gt15", Int64.Type}, {"rule_d_gt20", Int64.Type}, {"rule_d_gt15_or_u_lt6", Int64.Type},
        {"rule_d_gt15_and_s_ge5", Int64.Type}, {"rule_u_lt6", Int64.Type}, {"rule_s_ge5", Int64.Type},
        {"rule_t_ge24", Int64.Type}
    }, "en-US")
in
    Typed
```

## `dim_plan` (9 rows)

```
let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_plan.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Promoted, {
        {"plan_key", Int64.Type}, {"PlanType", type text}, {"AgreementDuration", type text},
        {"plan_label", type text}, {"plan_type_order", Int64.Type}, {"agreement_order", Int64.Type}
    }, "en-US")
in
    Typed
```

## `dim_risk_tier` (4 rows)

```
let
    Source = Csv.Document(File.Contents(DataFolder & "\audit\risk_tier_summary.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Kept = Table.SelectColumns(Promoted, {"risk_tier", "risk_tier_rank", "definition", "recommended_action"}),
    Typed = Table.TransformColumnTypes(Kept, {
        {"risk_tier", type text}, {"risk_tier_rank", Int64.Type}, {"definition", type text},
        {"recommended_action", type text}
    }, "en-US")
in
    Typed
```

## `threshold_summary` (14 rows)

```
let
    Source = Csv.Document(File.Contents(DataFolder & "\threshold_summary.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Promoted, {
        {"rule_id", type text}, {"rule", type text}, {"family", type text},
        {"sql_condition", type text}, {"flagged", Int64.Type}, {"flagged_pct", type number},
        {"tp", Int64.Type}, {"fp", Int64.Type}, {"fn", Int64.Type},
        {"tn", Int64.Type}, {"precision", type number}, {"recall", type number},
        {"f1", type number}, {"accuracy", type number}, {"spend_flagged", Int64.Type},
        {"churned_spend_captured", Int64.Type}, {"churned_spend_captured_pct", type number}, {"note", type text}
    }, "en-US")
in
    Typed
```

## `interaction_matrix` (16 rows)

```
let
    Source = Csv.Document(File.Contents(DataFolder & "\interaction_matrix.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Promoted, {
        {"delay_band", type text}, {"support_band", type text}, {"low_usage_flag", Int64.Type},
        {"usage_group", type text}, {"customers", Int64.Type}, {"churned", Int64.Type},
        {"churn_rate_pct", type number}, {"total_spend", Int64.Type}, {"churned_spend", Int64.Type}
    }, "en-US")
in
    Typed
```
