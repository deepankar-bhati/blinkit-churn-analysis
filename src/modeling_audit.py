"""Logistic-regression baseline audit with 5-fold stratified cross-validation.

Models (all: StandardScaler fitted inside the Pipeline, so each fold's scaling uses only its
training rows; default L2 penalty, alpha = 1.0, which older scikit-learn versions call C = 1.0):
  full     7 numeric features (standardized) + 3 categoricals (one-hot, first level dropped)
  flags-4  4 binary cliff flags: delay > 15, support >= 5, usage < 6, tenure >= 24
  flags-5  flags-4 + delay > 20
Plus an unfitted reference: the 4-level risk_tier rank used directly as a score (in-sample).

The flag cut points were first read off the full dataset, so cut_points_by_fold() picks them again
from each training fold alone to check that this does not flatter the flag models.

Writes data/processed/audit/lr_cv_auc.csv, lr_coefficients.csv, lr_cut_points.csv and
docs/model_audit.md.
Run from the repo root:  python src/modeling_audit.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, cross_validate
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

import build_tables as bt
import config as cfg


def _pipeline(numeric: list[str], categorical: list[str] | None = None) -> Pipeline:
    transformers = [("num", StandardScaler(), numeric)]
    if categorical:
        levels = [cfg.CATEGORY_LEVELS[c] for c in categorical]
        transformers.append(("cat", OneHotEncoder(categories=levels, drop="first"), categorical))
    return Pipeline([("prep", ColumnTransformer(transformers)),
                     ("lr", LogisticRegression(max_iter=2000))])


MODELS = {
    "full (7 numeric + 3 categorical)": (_pipeline(cfg.MODEL_NUMERIC, cfg.MODEL_CATEGORICAL),
                                         cfg.MODEL_NUMERIC + cfg.MODEL_CATEGORICAL),
    "flags-4 (delay>15, support>=5, usage<6, tenure>=24)": (_pipeline(cfg.FLAGS_4), cfg.FLAGS_4),
    "flags-5 (flags-4 + delay>20)": (_pipeline(cfg.FLAGS_5), cfg.FLAGS_5),
}


# Steps to pick per column, and the first value after each step that the flags use.
FLAG_CUTS = {"BillingDelay": [cfg.DELAY_CLIFF + 1, cfg.DELAY_SECOND_STEP + 1],
             "SupportCalls": [cfg.SUPPORT_CLIFF], "ServiceUsageRate": [cfg.USAGE_CLIFF],
             "Tenure": [cfg.TENURE_CLIFF]}


def _folds() -> StratifiedKFold:
    return StratifiedKFold(n_splits=cfg.CV_FOLDS, shuffle=True, random_state=cfg.RANDOM_STATE)


def cut_points_by_fold(df: pd.DataFrame) -> pd.DataFrame:
    """Pick each column's strongest churn steps (largest |z|) using only the training rows."""
    rows = []
    for fold, (train, _) in enumerate(_folds().split(df, df["Churn"]), 1):
        for col, used in FLAG_CUTS.items():
            by_value = df.iloc[train].groupby(col)["Churn"].agg(["sum", "size"])
            z = pd.Series([abs(bt._step_z(k1, n1, k2, n2)) for (k1, n1), (k2, n2)
                           in zip(by_value.to_numpy()[:-1], by_value.to_numpy()[1:])],
                          index=by_value.index[1:])
            picked = sorted(int(v) for v in z.nlargest(len(used)).index)
            rows.append({"fold": fold, "column": col, "cut_picked": " and ".join(map(str, picked)),
                         "cut_used": " and ".join(map(str, used)), "same": picked == used})
    return pd.DataFrame(rows)


def run_audit(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    y = df["Churn"].to_numpy()
    cv = _folds()
    auc_rows, coef_rows = [], []
    for name, (model, features) in MODELS.items():
        X = df[features]
        res = cross_validate(model, X, y, cv=cv, scoring="roc_auc", return_estimator=True)
        oof = cross_val_predict(model, X, y, cv=cv, method="predict_proba")[:, 1]
        folds = res["test_score"]
        auc_rows.append({"model": name, "n_features": len(features),
                         **{f"fold_{i}": round(s, 4) for i, s in enumerate(folds, 1)},
                         "mean_auc": round(folds.mean(), 4), "sd_auc": round(folds.std(ddof=1), 4),
                         "pooled_oof_auc": round(roc_auc_score(y, oof), 4),
                         "evaluation": "5-fold stratified CV, out-of-fold"})
        names = res["estimator"][0].named_steps["prep"].get_feature_names_out()
        coefs = np.vstack([est.named_steps["lr"].coef_[0] for est in res["estimator"]])
        for j, feat in enumerate(names):
            kind, feature = feat.split("__", 1)
            coef_rows.append({"model": name, "feature": feature,
                              "scale": "per 1 SD" if kind == "num" else "0 -> 1",
                              "coef_mean": round(coefs[:, j].mean(), 4),
                              "coef_sd_across_folds": round(coefs[:, j].std(ddof=1), 4),
                              "odds_ratio": round(float(np.exp(coefs[:, j].mean())), 4)})
    rubric_auc = roc_auc_score(y, -df["risk_tier_rank"].to_numpy())
    # The rubric reads BillingDelay, SupportCalls and ServiceUsageRate only.
    auc_rows.append({"model": "risk_tier rank (unfitted rubric)", "n_features": 3,
                     "mean_auc": round(rubric_auc, 4), "pooled_oof_auc": None,
                     "evaluation": "in-sample; no parameters fitted"})
    auc = pd.DataFrame(auc_rows)
    coefs = pd.DataFrame(coef_rows)
    # Per-SD and 0 -> 1 coefficients are on different scales, so rank them separately.
    size = coefs["coef_mean"].abs()
    coefs["rank_within_scale"] = (size.groupby([coefs["model"], coefs["scale"]])
                                  .rank(method="first", ascending=False).astype(int))
    coefs = coefs.assign(size=size).sort_values(["model", "size"], ascending=[True, False])
    return auc, coefs.drop(columns="size").reset_index(drop=True)


def _md_table(frame: pd.DataFrame) -> str:
    cols = list(frame.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, row in frame.iterrows():
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |")
    return "\n".join(lines)


def write_markdown(auc: pd.DataFrame, coefs: pd.DataFrame, cuts: pd.DataFrame) -> str:
    by = auc.set_index("model")
    full, f4, f5 = (by.loc[m, "mean_auc"] for m in list(MODELS))
    rubric = by.loc["risk_tier rank (unfitted rubric)", "mean_auc"]
    full_coefs = coefs[coefs["model"] == list(MODELS)[0]].drop(columns="model")
    flag_coefs = coefs[coefs["model"] == list(MODELS)[2]].drop(columns="model")
    cut_table = cuts.pivot(index="fold", columns="column", values="cut_picked")[list(FLAG_CUTS)]
    same_folds = int(cuts.groupby("fold")["same"].all().sum())
    text = f"""# Model audit (generated)

> Generated by `src/modeling_audit.py`. Do not edit by hand; rerun the script.
> Data: IIT Guwahati Strategy Storm 2025, Round 2 case dataset (16,093 rows).
> The data is synthetic.

## Cross-validated ROC-AUC (5-fold StratifiedKFold, shuffle, seed {cfg.RANDOM_STATE})

{_md_table(auc.drop(columns=["evaluation"]))}

## Standardized coefficients: full model (mean +/- sd across the 5 fold fits)

Numeric features are standardized inside each fold, so coefficients (and `odds_ratio`) are
per 1 SD. Categorical dummies are unscaled 0/1 against the baseline level (Female, Basic,
Monthly), so theirs are per 0 -> 1 switch. The two scales are not directly comparable, so
`rank_within_scale` ranks each group on its own.

{_md_table(full_coefs)}

## Coefficients: flags-5 model

The 0/1 flags are also standardized inside each fold, so coefficients are per 1 SD of the flag.

{_md_table(flag_coefs)}

## Are the flag cut points overfitted?

The cut points were first read off the full dataset. This table picks them again from each
training fold alone, taking the strongest churn steps by |z|. Each value is the first one after
the step, so a `BillingDelay` of 16 means the flag `delay > 15`.

{_md_table(cut_table.reset_index())}

They match the cut points used in the flags in {same_folds} of {cfg.CV_FOLDS} folds.

## Why the AUC is high, and what it does not mean

- A linear model on raw features reaches a mean AUC of {full:.4f}. Five binary flags placed at
  the data's step boundaries reach {f5:.4f} (four flags: {f4:.4f}), and the unfitted
  4-level risk rubric scores {rubric:.4f} in-sample.
- The flags beat the raw linear model because the signal is step-shaped: one linear term in
  `BillingDelay` cannot represent a jump between day 15 and day 16, while a 0/1 flag can.
- Churn in this file is produced by piecewise step functions (delay 15->16, support 4->5,
  usage 5->6, tenure 23->24, plus delay 20->21), with whole cells at exactly 0% or 100% churn.
  High AUC here measures how well a model recovers those synthetic boundaries, not how well
  it would predict churn for a real quick-commerce customer base.
- `Sex_Male` has the largest coefficient of the categorical features. Sex is a protected
  attribute: it is reported for transparency but deliberately excluded from the risk rubric.
- Real behavioural data has no clean cliffs, so these AUCs should not be quoted as expected
  production performance.
- Caveat on the flag models: which features to flag, and how many steps to use, was decided
  after looking at the full dataset. The cut points themselves are stable across folds (table
  above), so this is unlikely to change the AUCs much, but they are not strictly out-of-sample.
"""
    cfg.MODEL_AUDIT_MD.parent.mkdir(parents=True, exist_ok=True)
    cfg.MODEL_AUDIT_MD.write_text(text, encoding="utf-8", newline="\n")
    return text


def main() -> None:
    df = bt.add_derived(bt.load_raw())
    auc, coefs = run_audit(df)
    cuts = cut_points_by_fold(df)
    cfg.AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    auc.to_csv(cfg.AUDIT_DIR / "lr_cv_auc.csv", index=False, lineterminator="\n")
    coefs.to_csv(cfg.AUDIT_DIR / "lr_coefficients.csv", index=False, lineterminator="\n")
    cuts.to_csv(cfg.AUDIT_DIR / "lr_cut_points.csv", index=False, lineterminator="\n")
    write_markdown(auc, coefs, cuts)
    print(auc[["model", "mean_auc", "sd_auc", "pooled_oof_auc"]].to_string(index=False))
    print()
    print(coefs[["model", "feature", "coef_mean", "coef_sd_across_folds"]].to_string(index=False))
    print(f"\nCut points picked again on each training fold: {int(cuts['same'].sum())} of "
          f"{len(cuts)} match the ones used")
    print(f"\nWrote {cfg.MODEL_AUDIT_MD.relative_to(cfg.ROOT)} and audit/lr_*.csv")


if __name__ == "__main__":
    main()
