-- Cohort and risk queries for the Blinkit Churn audit (DuckDB dialect).
-- Source: data/processed/fact_customers.csv + dim_plan.csv, built by src/build_tables.py from
-- the IIT Guwahati Strategy Storm 2025, Round 2 case dataset.
-- TotalExpenditure is in unspecified currency units.
--
-- Each block starts with "-- name: <id>" and is run by src/run_sql.py; tests/test_pipeline.py
-- checks every block against the Python outputs. Cut points mirror src/config.py:
--   initial delay threshold 10 | delay cliff 15 | second delay step 20 | support cliff 5
--   usage cliff 6 (low usage = ServiceUsageRate < 6) | tenure cliff 24 | initial tenure 20
-- A block tagged "-- kind: list" returns customer-level rows.

-- name: setup
CREATE OR REPLACE VIEW fact_customers AS
SELECT *
FROM read_csv('data/processed/fact_customers.csv', header = true,
              types = {'tenure_band': 'VARCHAR', 'tenure_cliff_band': 'VARCHAR',
                       'delay_band': 'VARCHAR', 'support_band': 'VARCHAR',
                       'age_band': 'VARCHAR', 'spend_band': 'VARCHAR'});
CREATE OR REPLACE VIEW dim_plan AS
SELECT * FROM read_csv('data/processed/dim_plan.csv', header = true);

-- name: overall_kpis
SELECT COUNT(*)                                AS customers,
       SUM(Churn)                              AS churned,
       ROUND(100.0 * AVG(Churn), 4)            AS churn_rate_pct,
       SUM(TotalExpenditure)                   AS total_spend,
       SUM(TotalExpenditure * Churn)           AS churned_spend
FROM fact_customers;

-- name: churn_by_plan
-- Star-schema join: plan attributes live only in dim_plan.
SELECT d.plan_key, d.PlanType, d.AgreementDuration,
       COUNT(*)                                AS customers,
       SUM(f.Churn)                            AS churned,
       ROUND(100.0 * AVG(f.Churn), 4)          AS churn_rate_pct
FROM fact_customers AS f
JOIN dim_plan AS d USING (plan_key)
GROUP BY ALL
ORDER BY d.plan_key;

-- name: segment_rollup
-- One row per (dimension, segment): churn and spend for every banded dimension.
WITH long AS (
    UNPIVOT (
        SELECT Churn, TotalExpenditure, Sex, tenure_band, tenure_cliff_band, delay_band,
               support_band, age_band, spend_band, risk_tier
        FROM fact_customers
    )
    ON Sex, tenure_band, tenure_cliff_band, delay_band, support_band, age_band, spend_band,
       risk_tier
    INTO NAME dimension VALUE segment
)
SELECT dimension, segment,
       COUNT(*)                                AS customers,
       SUM(Churn)                              AS churned,
       ROUND(100.0 * AVG(Churn), 4)            AS churn_rate_pct,
       SUM(TotalExpenditure)                   AS total_spend
FROM long
GROUP BY dimension, segment
ORDER BY dimension, segment;

-- name: tenure_cliff_window
-- Month-by-month churn around the 23 -> 24 step; LAG gives the step size in points.
SELECT Tenure,
       COUNT(*)                                AS customers,
       ROUND(100.0 * AVG(Churn), 4)            AS churn_rate_pct,
       ROUND(100.0 * AVG(Churn) - LAG(100.0 * AVG(Churn)) OVER (ORDER BY Tenure), 4) AS step_pp
FROM fact_customers
WHERE Tenure BETWEEN 18 AND 30
GROUP BY Tenure
ORDER BY Tenure;

-- name: delay_11_15_false_positives
-- Customers flagged by the initial "> 10 days" rule but not by the 15 -> 16 cliff rule.
SELECT COUNT(*)                                AS flagged_by_gt10_not_gt15,
       SUM(Churn)                              AS true_positives,
       COUNT(*) - SUM(Churn)                   AS false_positives,
       ROUND(100.0 * AVG(Churn), 4)            AS churn_rate_pct,
       SUM(TotalExpenditure)                   AS spend_flagged
FROM fact_customers
WHERE BillingDelay > 10 AND BillingDelay <= 15;

-- name: delay_low_band_by_usage
-- 0-10d vs 11-15d, split by usage: every churner below the delay cliff has usage < 6.
SELECT delay_band,
       CASE WHEN ServiceUsageRate < 6 THEN 'Usage < 6' ELSE 'Usage >= 6' END AS usage_group,
       COUNT(*)                                AS customers,
       SUM(Churn)                              AS churned,
       COUNT(*) - SUM(Churn)                   AS non_churned,
       ROUND(100.0 * AVG(Churn), 4)            AS churn_rate_pct
FROM fact_customers
WHERE BillingDelay <= 15
GROUP BY ALL
ORDER BY delay_band, usage_group;

-- name: rule_confusion
-- Confusion matrix for the initial rule and the cliff rules, recomputed from raw columns.
WITH flags AS (
    SELECT Churn, TotalExpenditure,
           BillingDelay > 10                               AS d_gt10,
           BillingDelay > 10 AND ServiceUsageRate < 6      AS d10_and_u_lt6,
           BillingDelay > 10 OR ServiceUsageRate < 6       AS d10_or_u_lt6,
           BillingDelay > 15                               AS d_gt15,
           BillingDelay > 15 AND SupportCalls >= 5         AS d_gt15_and_s_ge5,
           BillingDelay > 15 OR ServiceUsageRate < 6       AS d_gt15_or_u_lt6
    FROM fact_customers
),
long AS (
    UNPIVOT flags
    ON d_gt10, d10_and_u_lt6, d10_or_u_lt6, d_gt15, d_gt15_and_s_ge5, d_gt15_or_u_lt6
    INTO NAME rule_id VALUE flagged
)
SELECT rule_id,
       count_if(flagged)                                   AS flagged,
       count_if(flagged AND Churn = 1)                     AS tp,
       count_if(flagged AND Churn = 0)                     AS fp,
       count_if(NOT flagged AND Churn = 1)                 AS fn,
       ROUND(count_if(flagged AND Churn = 1) / count_if(flagged), 4)       AS precision,
       ROUND(count_if(flagged AND Churn = 1) / SUM(Churn), 4)              AS recall,
       SUM(TotalExpenditure) FILTER (WHERE flagged AND Churn = 1)          AS churned_spend_captured
FROM long
GROUP BY rule_id
ORDER BY rule_id;

-- name: risk_tier_spend_concentration
-- Spend held by each tier and the cumulative share of churned spend captured top-down.
WITH tiers AS (
    SELECT risk_tier, risk_tier_rank,
           COUNT(*)                            AS customers,
           SUM(Churn)                          AS churned,
           SUM(TotalExpenditure)               AS total_spend,
           SUM(TotalExpenditure * Churn)       AS churned_spend
    FROM fact_customers
    GROUP BY ALL
)
SELECT risk_tier, risk_tier_rank, customers, churned,
       ROUND(100.0 * churned / customers, 4)                               AS churn_rate_pct,
       total_spend, churned_spend,
       ROUND(100.0 * total_spend / SUM(total_spend) OVER (), 4)            AS spend_share_pct,
       ROUND(100.0 * churned_spend / SUM(churned_spend) OVER (), 4)        AS churned_spend_share_pct,
       SUM(churned_spend) OVER (ORDER BY risk_tier_rank)                   AS cumulative_churned_spend,
       ROUND(100.0 * SUM(churned_spend) OVER (ORDER BY risk_tier_rank)
             / SUM(churned_spend) OVER (), 4)                              AS cumulative_churned_spend_pct
FROM tiers
ORDER BY risk_tier_rank;

-- name: spend_decile_risk
-- NTILE over the whole base: how risk tiers spread across spend deciles (1 = highest spend).
-- Recomputed here with NTILE; tests check it equals the stored fact_customers.spend_decile.
WITH ranked AS (
    SELECT * EXCLUDE (spend_decile),
           NTILE(10) OVER (ORDER BY TotalExpenditure DESC, UserID) AS spend_decile
    FROM fact_customers
)
SELECT spend_decile,
       COUNT(*)                                            AS customers,
       MIN(TotalExpenditure)                               AS min_spend,
       MAX(TotalExpenditure)                               AS max_spend,
       count_if(risk_tier = 'Critical')                    AS critical_customers,
       count_if(risk_tier IN ('Critical', 'High'))         AS at_risk_customers,
       ROUND(100.0 * AVG(Churn), 4)                        AS churn_rate_pct
FROM ranked
GROUP BY spend_decile
ORDER BY spend_decile;

-- name: retention_target_list
-- kind: list
-- Top 50 at-risk customers (Critical, then High) inside the top spend decile.
-- Ranking uses only risk_tier and spend; Churn is shown for audit, never used to rank.
WITH ranked AS (
    SELECT UserID, plan_key, risk_tier, risk_tier_rank, risk_tier_reason, TotalExpenditure,
           BillingDelay, SupportCalls, ServiceUsageRate, Tenure, Churn,
           NTILE(10) OVER (ORDER BY TotalExpenditure DESC, UserID) AS spend_decile
    FROM fact_customers
)
SELECT ROW_NUMBER() OVER (ORDER BY risk_tier_rank, TotalExpenditure DESC, UserID) AS priority,
       UserID, plan_key, risk_tier, risk_tier_reason, TotalExpenditure, spend_decile,
       BillingDelay, SupportCalls, ServiceUsageRate, Tenure,
       Churn AS churn_label_audit_only
FROM ranked
WHERE spend_decile = 1 AND risk_tier IN ('Critical', 'High')
QUALIFY priority <= 50
ORDER BY priority;
