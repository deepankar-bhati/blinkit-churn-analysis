"""Build Power BI-ready tables from the Strategy Storm 2025, Round 2 case dataset.

Steps: verify the raw file (SHA-256, shape, schema, nulls, duplicates, UserID sequence,
value ranges) -> add derived columns (bands, usage_pct, rule flags, risk_tier) -> export a
star schema and aggregate audit tables to data/processed/.

Run from the repo root:  python src/build_tables.py
Prints aggregates only; never prints raw rows.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

import config as cfg

ROUND = 4  # decimals kept for rates and percentages in exported aggregate tables


class IntegrityError(RuntimeError):
    """Raised when the raw file is not the audited dataset."""


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise IntegrityError(message)


# ------------------------------------------------------------------------ load + verify
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_raw(df: pd.DataFrame) -> None:
    _check(df.shape == cfg.EXPECTED_SHAPE, f"shape {df.shape} != {cfg.EXPECTED_SHAPE}")
    _check(list(df.columns) == cfg.EXPECTED_COLUMNS, f"columns differ: {list(df.columns)}")
    _check(int(df.isna().sum().sum()) == 0, "raw data contains nulls")
    _check(int(df.duplicated().sum()) == 0, "raw data contains duplicate rows")
    for col in cfg.NUMERIC_COLUMNS:
        _check(pd.api.types.is_integer_dtype(df[col]), f"{col} is not integer-typed")
    _check(bool((df["UserID"].to_numpy() == np.arange(1, len(df) + 1)).all()),
           "UserID is not the sequence 1..N")
    for col, (lo, hi) in cfg.VALUE_RANGES.items():
        _check(bool(df[col].between(lo, hi).all()), f"{col} outside [{lo}, {hi}]")
    for col, levels in cfg.CATEGORY_LEVELS.items():
        _check(set(df[col].unique()) == set(levels), f"{col} levels differ from {levels}")


def load_raw(path: Path = cfg.RAW_CSV) -> pd.DataFrame:
    _check(path.exists(), f"Raw file not found: {path}. It is not included in this repo: "
                          "see 'Run it' in README.md.")
    digest = sha256_file(path)
    _check(digest == cfg.EXPECTED_SHA256, f"SHA-256 mismatch: got {digest}")
    df = pd.read_csv(path)
    validate_raw(df)
    return df


# ------------------------------------------------------------------------ derivations
def assign_band(values: pd.Series, bands: list[tuple[int, int, str]]) -> pd.Series:
    """Map integers to inclusive (low, high, label) bands; every value must hit exactly one."""
    conditions = [values.between(lo, hi) for lo, hi, _ in bands]
    hits = np.sum(conditions, axis=0)
    _check(bool((hits == 1).all()), f"{values.name}: bands overlap or leave gaps")
    labels = np.select(conditions, [label for _, _, label in bands], default="")
    return pd.Series(labels, index=values.index, dtype="str")


def assign_risk_tier(df: pd.DataFrame) -> pd.DataFrame:
    """Top-down tier assignment from config.RISK_TIERS (first match wins)."""
    tier = pd.Series("", index=df.index, dtype="str")
    remaining = pd.Series(True, index=df.index)
    for name, _, expr, _, _ in cfg.RISK_TIERS:
        match = remaining if expr is None else remaining & df.eval(expr)
        tier[match] = name
        remaining &= ~match
    _check(not bool(remaining.any()), "some customers were not assigned a risk tier")

    d15 = df["BillingDelay"] > cfg.DELAY_CLIFF
    u_low = df["ServiceUsageRate"] < cfg.USAGE_CLIFF
    high = tier == "High"
    reason = np.select(
        [tier == "Critical", high & d15 & u_low, high & d15, high & u_low,
         tier == "Watch", tier == "Low"],
        ["Delay > 15d + support >= 5", "Delay > 15d + usage < 6",
         "Delay > 15d (support <= 4)", "Usage < 6 (delay <= 15d)",
         "Delay 11-15d, usage >= 6", "Delay <= 10d, usage >= 6"],
        default="",
    )
    rank = tier.map({name: rank for name, rank, *_ in cfg.RISK_TIERS}).astype(int)
    return pd.DataFrame({"risk_tier": tier, "risk_tier_rank": rank,
                         "risk_tier_reason": pd.Series(reason, index=df.index, dtype="str")})


def spend_deciles(df: pd.DataFrame, n_tiles: int = 10) -> pd.Series:
    """NTILE(n) over TotalExpenditure DESC, UserID ASC: identical to the SQL window function
    (first n % N buckets get one extra row). Decile 1 = highest spend."""
    order = df.sort_values(["TotalExpenditure", "UserID"], ascending=[False, True]).index
    n = len(df)
    sizes = [n // n_tiles + (i < n % n_tiles) for i in range(n_tiles)]
    return pd.Series(np.repeat(np.arange(1, n_tiles + 1), sizes), index=order).reindex(df.index)


def add_derived(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["tenure_band"] = assign_band(df["Tenure"], cfg.TENURE_BANDS)
    df["tenure_cliff_band"] = assign_band(df["Tenure"], cfg.TENURE_CLIFF_BANDS)
    df["delay_band"] = assign_band(df["BillingDelay"], cfg.DELAY_BANDS)
    df["support_band"] = assign_band(df["SupportCalls"], cfg.SUPPORT_BANDS)
    df["age_band"] = assign_band(df["CustomerAge"], cfg.AGE_BANDS)
    df["spend_band"] = assign_band(df["TotalExpenditure"], cfg.SPEND_BANDS)
    df["spend_decile"] = spend_deciles(df)
    df["usage_pct"] = (df["ServiceUsageRate"] / cfg.USAGE_SCALE_MAX * 100).round(ROUND)
    df["low_usage_flag"] = (df["ServiceUsageRate"] < cfg.USAGE_CLIFF).astype(int)
    df = pd.concat([df, assign_risk_tier(df)], axis=1)
    for rule_id, _, _, expr, _ in cfg.RULES:
        df[f"rule_{rule_id}"] = df.eval(expr).astype(int)
    return df


# ------------------------------------------------------------------------ star schema
def build_dim_plan(df: pd.DataFrame) -> pd.DataFrame:
    plan_order = {v: i for i, v in enumerate(cfg.CATEGORY_LEVELS["PlanType"], 1)}
    agree_order = {v: i for i, v in enumerate(cfg.CATEGORY_LEVELS["AgreementDuration"], 1)}
    dim = df[["PlanType", "AgreementDuration"]].drop_duplicates()
    dim = dim.assign(plan_type_order=dim["PlanType"].map(plan_order),
                     agreement_order=dim["AgreementDuration"].map(agree_order))
    dim = dim.sort_values(["plan_type_order", "agreement_order"]).reset_index(drop=True)
    dim.insert(0, "plan_key", np.arange(1, len(dim) + 1))
    dim["plan_label"] = dim["PlanType"] + " / " + dim["AgreementDuration"]
    return dim[["plan_key", "PlanType", "AgreementDuration", "plan_label",
                "plan_type_order", "agreement_order"]]


FACT_COLUMNS = (
    ["UserID", "plan_key", "CustomerAge", "Sex", "Tenure", "ServiceUsageRate", "SupportCalls",
     "BillingDelay", "TotalExpenditure", "RecentActivity", "Churn",
     "tenure_band", "tenure_cliff_band", "delay_band", "support_band", "age_band",
     "spend_band", "spend_decile", "usage_pct", "low_usage_flag", "risk_tier", "risk_tier_rank",
     "risk_tier_reason"]
    + [f"rule_{r[0]}" for r in cfg.RULES]
)


def build_fact(df: pd.DataFrame, dim_plan: pd.DataFrame) -> pd.DataFrame:
    fact = df.merge(dim_plan[["plan_key", "PlanType", "AgreementDuration"]],
                    on=["PlanType", "AgreementDuration"], how="left", validate="many_to_one")
    _check(int(fact["plan_key"].isna().sum()) == 0, "fact rows without a plan_key")
    fact = fact.sort_values("UserID").reset_index(drop=True)
    return fact[FACT_COLUMNS]


# ------------------------------------------------------------------------ aggregates
def _outcome_summary(frame: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    out = (frame.assign(churned_spend=frame["TotalExpenditure"] * frame["Churn"])
           .groupby(by, observed=True, sort=True)
           .agg(customers=("Churn", "size"), churned=("Churn", "sum"),
                total_spend=("TotalExpenditure", "sum"), churned_spend=("churned_spend", "sum"))
           .reset_index())
    out.insert(len(by) + 2, "churn_rate_pct", (100 * out["churned"] / out["customers"]).round(ROUND))
    return out


def evaluate_rules(df: pd.DataFrame) -> pd.DataFrame:
    y = df["Churn"].astype(bool)
    spend = df["TotalExpenditure"]
    n, total_churn_spend = len(df), int(spend[y].sum())
    rows = []
    for rule_id, label, family, _, sql in cfg.RULES:
        flag = df[f"rule_{rule_id}"].astype(bool)
        tp, fp = int((flag & y).sum()), int((flag & ~y).sum())
        fn, tn = int((~flag & y).sum()), int((~flag & ~y).sum())
        precision = tp / (tp + fp) if tp + fp else float("nan")
        recall = tp / (tp + fn)
        f1 = 2 * precision * recall / (precision + recall) if tp else 0.0
        captured = int(spend[flag & y].sum())
        rows.append({
            "rule_id": rule_id, "rule": label, "family": family, "sql_condition": sql,
            "flagged": tp + fp, "flagged_pct": round(100 * (tp + fp) / n, ROUND),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, ROUND), "recall": round(recall, ROUND),
            "f1": round(f1, ROUND), "accuracy": round((tp + tn) / n, ROUND),
            "spend_flagged": int(spend[flag].sum()), "churned_spend_captured": captured,
            "churned_spend_captured_pct": round(100 * captured / total_churn_spend, ROUND),
            "note": cfg.RULE_NOTES.get(rule_id),  # None -> blank cell in CSV / Power BI
        })
    return pd.DataFrame(rows)


def build_interaction_matrix(df: pd.DataFrame) -> pd.DataFrame:
    out = _outcome_summary(df, ["delay_band", "support_band", "low_usage_flag"])
    out.insert(3, "usage_group", np.where(out["low_usage_flag"] == 1, "Usage < 6", "Usage >= 6"))
    _check(len(out) == len(cfg.DELAY_BANDS) * len(cfg.SUPPORT_BANDS) * 2,
           "interaction matrix has empty cells")
    return out


# ------------------------------------------------------------------------ audit tables
def tenure_binnings(df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for scheme, bins in cfg.TENURE_BINNINGS.items():
        bands = [(lo, hi, f"{lo}-{hi}") for lo, hi in bins]
        frame = df.assign(band=assign_band(df["Tenure"], bands))
        out = _outcome_summary(frame, ["band"])
        out["lo"] = out["band"].str.split("-").str[0].astype(int)
        out = out.sort_values("lo").drop(columns="lo")
        out.insert(0, "scheme", scheme)
        out["is_max_band"] = out["churn_rate_pct"] == out["churn_rate_pct"].max()
        parts.append(out)
    return pd.concat(parts, ignore_index=True)


def step_profile(df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for col in cfg.CLIFF_PROFILE_COLUMNS:
        out = _outcome_summary(df, [col]).rename(columns={col: "value"})
        out.insert(0, "column", col)
        out["step_pp"] = out["churn_rate_pct"].diff().round(ROUND)
        out["customers_step"] = out["customers"].diff()
        parts.append(out)
    return pd.concat(parts, ignore_index=True)


def _step_z(k1: int, n1: int, k2: int, n2: int) -> float:
    """Two-proportion z statistic (pooled) for the churn-rate step between adjacent values."""
    p = (k1 + k2) / (n1 + n2)
    se = np.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    return (k2 / n2 - k1 / n1) / se


def largest_steps(profile: pd.DataFrame) -> pd.DataFrame:
    """Largest adjacent-value churn step per column, with a z statistic to separate real
    cliffs from sampling noise (each column has 10-59 adjacent comparisons, so |z| near 3 is
    within what noise alone produces; the true cliffs are far above that)."""
    rows = []
    for col, grp in profile.groupby("column", sort=False):
        grp = grp.reset_index(drop=True)
        z = [np.nan] + [_step_z(int(grp.loc[i - 1, "churned"]), int(grp.loc[i - 1, "customers"]),
                                int(grp.loc[i, "churned"]), int(grp.loc[i, "customers"]))
                        for i in range(1, len(grp))]
        grp["step_z"] = z
        i = int(grp["step_pp"].abs().idxmax())
        rest = grp.drop(index=i)
        rows.append({
            "column": col, "from_value": int(grp.loc[i - 1, "value"]),
            "to_value": int(grp.loc[i, "value"]),
            "churn_rate_from_pct": grp.loc[i - 1, "churn_rate_pct"],
            "churn_rate_to_pct": grp.loc[i, "churn_rate_pct"],
            "step_pp": grp.loc[i, "step_pp"],
            "step_z": round(float(grp.loc[i, "step_z"]), 2),
            "customers_from": int(grp.loc[i - 1, "customers"]),
            "customers_to": int(grp.loc[i, "customers"]),
            "adjacent_comparisons": len(grp) - 1,
            "next_largest_abs_z": round(float(rest["step_z"].abs().max()), 2),
        })
    return pd.DataFrame(rows)


def grid_cells(df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for scheme, bands in [("4 delay bands", cfg.DELAY_BANDS), ("3 delay bands", cfg.DELAY_BANDS_3)]:
        frame = df.assign(grid_delay_band=assign_band(df["BillingDelay"], bands),
                          usage_group=np.where(df["low_usage_flag"] == 1, "Usage < 6", "Usage >= 6"))
        out = _outcome_summary(frame, ["grid_delay_band", "support_band", "usage_group",
                                       "tenure_cliff_band"])
        out.insert(0, "scheme", scheme)
        out["all_or_nothing"] = out["churn_rate_pct"].isin([0.0, 100.0])
        parts.append(out)
    return pd.concat(parts, ignore_index=True)


def grid_summary(cells: pd.DataFrame, n_rows: int) -> pd.DataFrame:
    rows = []
    for scheme, grp in cells.groupby("scheme", sort=False):
        pure = grp[grp["all_or_nothing"]]
        rows.append({
            "scheme": scheme, "cells_nonempty": len(grp), "all_or_nothing_cells": len(pure),
            "zero_churn_cells": int((pure["churn_rate_pct"] == 0).sum()),
            "full_churn_cells": int((pure["churn_rate_pct"] == 100).sum()),
            "rows_in_all_or_nothing": int(pure["customers"].sum()),
            "rows_in_all_or_nothing_pct": round(100 * pure["customers"].sum() / n_rows, ROUND),
        })
    return pd.DataFrame(rows)


def correlations(df: pd.DataFrame) -> pd.DataFrame:
    rows = [{"feature": c, "kind": "numeric", "pearson_r": round(df[c].corr(df["Churn"]), ROUND)}
            for c in cfg.MODEL_NUMERIC]
    for col, levels in cfg.CATEGORY_LEVELS.items():
        for level in levels:
            dummy = (df[col] == level).astype(int)
            rows.append({"feature": f"{col}={level}", "kind": "indicator",
                         "pearson_r": round(dummy.corr(df["Churn"]), ROUND)})
    out = pd.DataFrame(rows)
    return out.sort_values("pearson_r", key=np.abs, ascending=False).reset_index(drop=True)


SEGMENT_DIMENSIONS = ["Sex", "PlanType", "AgreementDuration", "age_band", "spend_band",
                      "tenure_band", "tenure_cliff_band", "delay_band", "support_band",
                      "risk_tier"]


def segment_churn(df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for dim in SEGMENT_DIMENSIONS:
        out = _outcome_summary(df, [dim]).rename(columns={dim: "segment"})
        out.insert(0, "dimension", dim)
        parts.append(out)
    return pd.concat(parts, ignore_index=True)


def risk_tier_summary(df: pd.DataFrame) -> pd.DataFrame:
    out = _outcome_summary(df, ["risk_tier_rank", "risk_tier"])
    meta = {name: (definition, action) for name, _, _, definition, action in cfg.RISK_TIERS}
    out["customers_pct"] = (100 * out["customers"] / out["customers"].sum()).round(ROUND)
    out["spend_pct"] = (100 * out["total_spend"] / out["total_spend"].sum()).round(ROUND)
    out["churned_spend_pct"] = (100 * out["churned_spend"] / out["churned_spend"].sum()).round(ROUND)
    out["definition"] = out["risk_tier"].map(lambda t: meta[t][0])
    out["recommended_action"] = out["risk_tier"].map(lambda t: meta[t][1])
    return out


# Sub-segments of each tier, all built from the same step cut points as the tiers.
TIER_SUBSEGMENTS = [
    ("Critical", "Tenure >= 24", "Tenure >= 24"),
    ("Critical", "Tenure <= 23", "Tenure <= 23"),
    ("Critical", "Delay 16-20 & Support 5-10 & Tenure >= 24",
     "(BillingDelay <= 20) & (Tenure >= 24)"),
    ("High", "Delay 16-20 & Support <= 4 & Usage >= 6",
     "(BillingDelay > 15) & (BillingDelay <= 20) & (SupportCalls <= 4) & (ServiceUsageRate >= 6)"),
    ("High", "Delay 16-20 & Support <= 4 & Usage < 6",
     "(BillingDelay > 15) & (BillingDelay <= 20) & (SupportCalls <= 4) & (ServiceUsageRate < 6)"),
    ("High", "Delay 21-30 & Support <= 4", "(BillingDelay > 20) & (SupportCalls <= 4)"),
    ("High", "Delay <= 15 & Usage < 6", "(BillingDelay <= 15) & (ServiceUsageRate < 6)"),
    ("Watch", "All Watch", "BillingDelay >= 0"),
    ("Low", "All Low", "BillingDelay >= 0"),
]


def tier_subsegments(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for tier, label, expr in TIER_SUBSEGMENTS:
        sub = df[(df["risk_tier"] == tier) & df.eval(expr)]
        rows.append({"risk_tier": tier, "subsegment": label, "condition_within_tier": expr,
                     "customers": len(sub), "churned": int(sub["Churn"].sum()),
                     "churn_rate_pct": round(100 * sub["Churn"].mean(), ROUND) if len(sub) else None,
                     "total_spend": int(sub["TotalExpenditure"].sum())})
    return pd.DataFrame(rows)


def kpi_checksums(df: pd.DataFrame, rules: pd.DataFrame) -> pd.DataFrame:
    """Expected values for the Power BI DAX measures in docs/powerbi_spec.md."""
    y = df["Churn"] == 1
    spend = df["TotalExpenditure"]
    at_risk = df["risk_tier"].isin(cfg.AT_RISK_TIERS)
    crit = df["risk_tier"] == "Critical"
    r = rules.set_index("rule_id")

    def rate(mask):
        return 100 * df.loc[mask, "Churn"].mean()

    def precision_pct(rule_id):
        return 100 * r.loc[rule_id, "tp"] / r.loc[rule_id, "flagged"]

    def recall_pct(rule_id):
        return 100 * r.loc[rule_id, "tp"] / (r.loc[rule_id, "tp"] + r.loc[rule_id, "fn"])

    items = [
        ("Customers", len(df), "count"),
        ("Churned Customers", int(y.sum()), "count"),
        ("Churn Rate %", rate(np.ones(len(df), dtype=bool)), "%"),
        ("Total Spend", int(spend.sum()), cfg.SPEND_UNIT),
        ("Churned Spend", int(spend[y].sum()), cfg.SPEND_UNIT),
        ("Avg Usage %", df["usage_pct"].mean(), "% of 30"),
        ("Tenure > 20 Churn Rate %", rate(df["Tenure"] > cfg.INITIAL_TENURE_THRESHOLD), "%"),
        ("Female Churn Rate %", rate(df["Sex"] == "Female"), "%"),
        ("Male Churn Rate %", rate(df["Sex"] == "Male"), "%"),
        ("Critical Customers", int(crit.sum()), "count"),
        ("Critical Churn Rate %", rate(crit), "%"),
        ("Critical Churned Spend", int(spend[crit & y].sum()), cfg.SPEND_UNIT),
        ("At-Risk Customers (Critical+High)", int(at_risk.sum()), "count"),
        ("Spend at Risk (Critical+High)", int(spend[at_risk].sum()), cfg.SPEND_UNIT),
        ("At-Risk Churn Recall %", 100 * (at_risk & y).sum() / y.sum(), "%"),
        ("Delay 11-15 False Positives", int(r.loc["d_11_15", "fp"]), "count"),
        ("Initial Rule (>10d AND usage<6) Precision %", precision_pct("d10_and_u_lt6"), "%"),
        ("Initial Rule (>10d AND usage<6) Recall %", recall_pct("d10_and_u_lt6"), "%"),
        ("Delay > 10 Precision %", precision_pct("d_gt10"), "%"),
        ("Delay > 15 Precision %", precision_pct("d_gt15"), "%"),
    ]

    def fmt(v, unit):
        return f"{v:,.0f}" if unit == "count" else f"{v:,.2f}"

    return pd.DataFrame([{"measure": m, "expected_value": round(float(v), ROUND),
                          "expected_display": fmt(float(v), u), "unit": u} for m, v, u in items])


# ------------------------------------------------------------------------ orchestration
MAIN_TABLES = ["fact_customers", "dim_plan", "threshold_summary", "interaction_matrix"]


def build_all(raw: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    raw = load_raw() if raw is None else raw
    df = add_derived(raw)
    dim_plan = build_dim_plan(df)
    rules = evaluate_rules(df)
    profile = step_profile(df)
    cells = grid_cells(df)
    return {
        "fact_customers": build_fact(df, dim_plan),
        "dim_plan": dim_plan,
        "threshold_summary": rules,
        "interaction_matrix": build_interaction_matrix(df),
        "audit/tenure_binnings": tenure_binnings(df),
        "audit/step_profile": profile,
        "audit/largest_steps": largest_steps(profile),
        "audit/grid_cells": cells,
        "audit/grid_summary": grid_summary(cells, len(df)),
        "audit/correlations": correlations(df),
        "audit/segment_churn": segment_churn(df),
        "audit/risk_tier_summary": risk_tier_summary(df),
        "audit/tier_subsegments": tier_subsegments(df),
        "audit/kpi_checksums": kpi_checksums(df, rules),
    }


def output_path(name: str) -> Path:
    return cfg.PROCESSED_DIR / f"{name}.csv"


def write_tables(tables: dict[str, pd.DataFrame]) -> None:
    cfg.AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_csv(output_path(name), index=False, lineterminator="\n")


def main() -> None:
    raw = load_raw()
    print(f"Raw file verified: sha256 ok, shape {raw.shape}, 0 nulls, 0 duplicates")
    tables = build_all(raw)
    write_tables(tables)
    for name, frame in tables.items():
        print(f"  wrote {output_path(name).relative_to(cfg.ROOT)}  ({len(frame):,} x {frame.shape[1]})")
    fact = tables["fact_customers"]
    print(f"Churned: {int(fact['Churn'].sum()):,} ({100 * fact['Churn'].mean():.2f}%)")
    tiers = tables["audit/risk_tier_summary"]
    print(tiers[["risk_tier", "customers", "churned", "churn_rate_pct", "churned_spend"]]
          .to_string(index=False))


if __name__ == "__main__":
    main()
