"""Single source of truth for paths, integrity targets, thresholds, bands and rules.

Every cut point used anywhere in the repo is defined here. The SQL layer mirrors these
values and tests/test_pipeline.py checks that both layers agree.
"""

from __future__ import annotations

from pathlib import Path

# --------------------------------------------------------------------------- paths
ROOT = Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "data" / "raw" / "Strategy Storm 2025 - Round 2 dataset - SSDataset.csv"
PROCESSED_DIR = ROOT / "data" / "processed"
AUDIT_DIR = PROCESSED_DIR / "audit"
FIGURES_DIR = ROOT / "docs" / "figures"
SQL_FILE = ROOT / "sql" / "cohort_and_risk_queries.sql"
MODEL_AUDIT_MD = ROOT / "docs" / "model_audit.md"

# --------------------------------------------------------------- integrity targets
EXPECTED_SHA256 = "5efb9b8e0dbd560e17486127e6fc6ba9dee7d462ca4c1af0af24986114394f88"
EXPECTED_SHAPE = (16_093, 12)
EXPECTED_COLUMNS = [
    "UserID", "CustomerAge", "Sex", "Tenure", "ServiceUsageRate", "SupportCalls",
    "BillingDelay", "PlanType", "AgreementDuration", "TotalExpenditure",
    "RecentActivity", "Churn",
]
NUMERIC_COLUMNS = [
    "UserID", "CustomerAge", "Tenure", "ServiceUsageRate", "SupportCalls",
    "BillingDelay", "TotalExpenditure", "RecentActivity", "Churn",
]
CATEGORY_LEVELS = {
    "Sex": ["Female", "Male"],
    "PlanType": ["Basic", "Standard", "Premium"],
    "AgreementDuration": ["Monthly", "Quarterly", "Annual"],
}
# Observed integer ranges; a value outside these means the file is not the audited one.
VALUE_RANGES = {
    "CustomerAge": (18, 65), "Tenure": (1, 60), "ServiceUsageRate": (1, 30),
    "SupportCalls": (0, 10), "BillingDelay": (0, 30), "TotalExpenditure": (100, 1000),
    "RecentActivity": (1, 30), "Churn": (0, 1),
}

SPEND_UNIT = "currency units"  # TotalExpenditure has no stated currency.
USAGE_SCALE_MAX = 30           # ServiceUsageRate is an integer on 1..30.

# ---------------------------------------------------------------------- thresholds
# Step-function boundaries observed in the data (churn rate jumps between n and n+1).
DELAY_CLIFF = 15        # BillingDelay 15 -> 16
DELAY_SECOND_STEP = 20  # BillingDelay 16-20 vs 21-30
SUPPORT_CLIFF = 5       # SupportCalls 4 -> 5
USAGE_CLIFF = 6         # ServiceUsageRate 5 -> 6 (low usage = < 6)
TENURE_CLIFF = 24       # Tenure 23 -> 24
# Starting thresholds from the first version of the analysis, tested as-is.
INITIAL_DELAY_THRESHOLD = 10
INITIAL_TENURE_THRESHOLD = 20
INITIAL_USAGE_PCT_THRESHOLD = 20  # "usage rate < 20%": < 6 of 30 strictly; <= 6 also audited

# --------------------------------------------------------------------------- bands
# (low, high, label), inclusive on both ends. Labels sort correctly as text.
TENURE_BANDS = [(1, 11, "1-11"), (12, 23, "12-23"), (24, 35, "24-35"),
                (36, 47, "36-47"), (48, 60, "48-60")]
TENURE_CLIFF_BANDS = [(1, 23, "1-23"), (24, 60, "24-60")]
DELAY_BANDS = [(0, 10, "0-10d"), (11, 15, "11-15d"), (16, 20, "16-20d"), (21, 30, "21-30d")]
DELAY_BANDS_3 = [(0, 15, "0-15d"), (16, 20, "16-20d"), (21, 30, "21-30d")]
SUPPORT_BANDS = [(0, 4, "0-4"), (5, 10, "5-10")]
AGE_BANDS = [(18, 25, "18-25"), (26, 35, "26-35"), (36, 45, "36-45"),
             (46, 55, "46-55"), (56, 65, "56-65")]
SPEND_BANDS = [(100, 249, "100-249"), (250, 499, "250-499"),
               (500, 749, "500-749"), (750, 1000, "750-1000")]

# Alternative tenure binnings, audited for the "peaking at 54% mid-tenure" claim.
TENURE_BINNINGS = {
    "3-bin (20m)": [(1, 20), (21, 40), (41, 60)],
    "4-bin (15m)": [(1, 15), (16, 30), (31, 45), (46, 60)],
    "5-bin (12m)": [(1, 12), (13, 24), (25, 36), (37, 48), (49, 60)],
    "5-bin (cliff-aligned)": [(1, 11), (12, 23), (24, 35), (36, 47), (48, 60)],
    "6-bin (10m)": [(1, 10), (11, 20), (21, 30), (31, 40), (41, 50), (51, 60)],
    "split <=20 / >20": [(1, 20), (21, 60)],
    "split <=23 / >=24": [(1, 23), (24, 60)],
}

# Integer columns profiled value-by-value for step cliffs and row-density jumps.
CLIFF_PROFILE_COLUMNS = ["BillingDelay", "SupportCalls", "ServiceUsageRate", "Tenure",
                         "CustomerAge", "RecentActivity"]

# --------------------------------------------------------------------------- rules
# Building blocks: (pandas expression, SQL expression), both derived from the constants above.
_D10 = (f"(BillingDelay > {INITIAL_DELAY_THRESHOLD})", f"BillingDelay > {INITIAL_DELAY_THRESHOLD}")
_D15 = (f"(BillingDelay > {DELAY_CLIFF})", f"BillingDelay > {DELAY_CLIFF}")
_D20 = (f"(BillingDelay > {DELAY_SECOND_STEP})", f"BillingDelay > {DELAY_SECOND_STEP}")
_D11_15 = (f"(BillingDelay > {INITIAL_DELAY_THRESHOLD}) & (BillingDelay <= {DELAY_CLIFF})",
           f"BillingDelay BETWEEN {INITIAL_DELAY_THRESHOLD + 1} AND {DELAY_CLIFF}")
_U_LT6 = (f"(ServiceUsageRate < {USAGE_CLIFF})", f"ServiceUsageRate < {USAGE_CLIFF}")
_U_LE6 = (f"(ServiceUsageRate <= {USAGE_CLIFF})", f"ServiceUsageRate <= {USAGE_CLIFF}")
_S_GE5 = (f"(SupportCalls >= {SUPPORT_CLIFF})", f"SupportCalls >= {SUPPORT_CLIFF}")
_T_GT20 = (f"(Tenure > {INITIAL_TENURE_THRESHOLD})", f"Tenure > {INITIAL_TENURE_THRESHOLD}")
_T_GE24 = (f"(Tenure >= {TENURE_CLIFF})", f"Tenure >= {TENURE_CLIFF}")


def _and(a, b):
    return (f"{a[0]} & {b[0]}", f"{a[1]} AND {b[1]}")


def _or(a, b):
    return (f"{a[0]} | {b[0]}", f"({a[1]} OR {b[1]})")


# Each rule: (id, family, (pandas expr, SQL expr)). Label = the SQL expression.
# Fact-table flag column = "rule_" + id (0/1). Parity tests evaluate both expressions.
_RULE_SPECS = [
    ("d10_and_u_lt6", "Initial rule", _and(_D10, _U_LT6)),
    ("d10_and_u_le6", "Initial rule", _and(_D10, _U_LE6)),
    ("d10_or_u_lt6", "Initial rule", _or(_D10, _U_LT6)),
    ("d10_or_u_le6", "Initial rule", _or(_D10, _U_LE6)),
    ("d_gt10", "Initial rule", _D10),
    ("d_11_15", "False-positive zone", _D11_15),
    ("t_gt20", "Initial rule", _T_GT20),
    ("d_gt15", "Churn-jump rule", _D15),
    ("d_gt20", "Churn-jump rule", _D20),
    ("d_gt15_or_u_lt6", "Churn-jump rule", _or(_D15, _U_LT6)),
    ("d_gt15_and_s_ge5", "Churn-jump rule", _and(_D15, _S_GE5)),
    ("u_lt6", "Churn-jump rule", _U_LT6),
    ("s_ge5", "Churn-jump rule", _S_GE5),
    ("t_ge24", "Churn-jump rule", _T_GE24),
]
# Flattened: (id, label, family, pandas_expr, sql_expr)
RULES = [(rid, sql.strip("()"), fam, pd_expr, sql) for rid, fam, (pd_expr, sql) in _RULE_SPECS]
RULE_NOTES = {
    "d_gt15_and_s_ge5": "Identical to risk_tier = Critical",
    "d_gt15_or_u_lt6": "Identical to risk_tier IN (Critical, High)",
    "d_11_15": "Flagged by > 10 but not by > 15",
}

# ----------------------------------------------------------------------- risk tier
# (tier, rank, pandas expr or None for "everyone else", definition, recommended action)
# Evaluated top-down; first match wins. Only the step cut points above are used.
RISK_TIERS = [
    ("Critical", 1, _and(_D15, _S_GE5)[0],
     "Billing delay > 15d AND support calls >= 5",
     "Immediate human outreach: resolve billing, senior support, retention offer"),
    ("High", 2, _or(_D15, _U_LT6)[0],
     "Not Critical, and billing delay > 15d OR usage < 6 of 30",
     "Targeted retention: billing follow-up or usage re-activation campaign"),
    ("Watch", 3, _D11_15[0],
     "Billing delay 11-15d with usage >= 6",
     "Automated payment reminder only; no discount spend"),
    ("Low", 4, None, "Billing delay <= 10d with usage >= 6", "Business as usual"),
]
TIER_ORDER = [t[0] for t in RISK_TIERS]
AT_RISK_TIERS = ["Critical", "High"]

# ------------------------------------------------------------------------ modeling
CV_FOLDS = 5
RANDOM_STATE = 42
MODEL_NUMERIC = ["CustomerAge", "Tenure", "ServiceUsageRate", "SupportCalls",
                 "BillingDelay", "TotalExpenditure", "RecentActivity"]
MODEL_CATEGORICAL = ["Sex", "PlanType", "AgreementDuration"]
FLAGS_4 = ["rule_d_gt15", "rule_s_ge5", "rule_u_lt6", "rule_t_ge24"]
FLAGS_5 = FLAGS_4 + ["rule_d_gt20"]
