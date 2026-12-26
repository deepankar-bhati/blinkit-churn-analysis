"""Integrity, checksum-target, export and SQL-parity tests.

Run from the repo root after `python src/build_tables.py`:  pytest -v
Without the raw competition file (not included in the repo), the tests that need it are skipped
and the "committed tables" tests still run.
Tests never print raw rows; failures report counts and rates only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import build_tables as bt
import config as cfg
import modeling_audit
import run_sql

N_ROWS = 16_093
N_CHURNED = 7_620
PCT_TOL = 0.01  # percentage points

NO_RAW = "raw competition file not in data/raw/ (see 'Run it' in README.md)"
needs_raw = pytest.mark.skipif(not cfg.RAW_CSV.exists(), reason=NO_RAW)


# ----------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session")
def raw() -> pd.DataFrame:
    if not cfg.RAW_CSV.exists():
        pytest.skip(NO_RAW)
    return pd.read_csv(cfg.RAW_CSV)


@pytest.fixture(scope="session")
def tables(raw) -> dict[str, pd.DataFrame]:
    return bt.build_all(raw)


@pytest.fixture(scope="session")
def df(raw) -> pd.DataFrame:
    """Raw columns + derived columns (plan attributes still present)."""
    return bt.add_derived(raw)


@pytest.fixture(scope="session")
def sql(tables) -> dict[str, pd.DataFrame]:
    missing = [n for n in bt.MAIN_TABLES if not bt.output_path(n).exists()]
    if missing:
        pytest.fail(f"Missing exports {missing}: run `python src/build_tables.py` first.")
    return run_sql.run_all()


def churn_pct(frame: pd.DataFrame, mask) -> float:
    return 100 * frame.loc[mask, "Churn"].mean()


# ------------------------------------------- committed tables (run without the raw file)
@pytest.fixture(scope="module")
def committed() -> dict[str, pd.DataFrame]:
    return {"rules": pd.read_csv(bt.output_path("threshold_summary")).set_index("rule_id"),
            "tiers": pd.read_csv(bt.output_path("audit/risk_tier_summary")).set_index("risk_tier"),
            "steps": pd.read_csv(bt.output_path("audit/largest_steps")).set_index("column"),
            "matrix": pd.read_csv(bt.output_path("interaction_matrix")),
            "auc": pd.read_csv(bt.output_path("audit/lr_cv_auc")).set_index("model")}


def test_committed_tables_agree_on_totals(committed):
    rules, tiers, matrix = committed["rules"], committed["tiers"], committed["matrix"]
    assert (rules[["tp", "fp", "fn", "tn"]].sum(axis=1) == N_ROWS).all()
    assert (rules["tp"] + rules["fn"] == N_CHURNED).all()
    for table in (tiers, matrix):
        assert table["customers"].sum() == N_ROWS and table["churned"].sum() == N_CHURNED


def test_readme_figures_match_committed_tables(committed):
    """Every headline figure in README.md must be derivable from the committed tables."""
    rules, tiers, steps = committed["rules"], committed["tiers"], committed["steps"]
    d10, d15 = rules.loc["d10_or_u_lt6"], rules.loc["d_gt15_or_u_lt6"]
    figures = [f"{steps.loc[c, 'churn_rate_from_pct']:.1f}% to {steps.loc[c, 'churn_rate_to_pct']:.1f}%"
               for c in ("BillingDelay", "SupportCalls", "Tenure")]
    figures += [f"{rules.loc['d_11_15', 'fp']:,} false positives",
                f"flags {d10['flagged'] - d15['flagged']:,} fewer customers",
                f"flags {d15['flagged_pct']:.0f}% of customers",
                f"{100 * d15['fp'] / d15['flagged']:.0f}% of those flags are false alarms",
                f"{tiers.loc['Critical', 'customers_pct']:.0f}% of customers hold "
                f"{tiers.loc['Critical', 'churned_spend_pct']:.0f}% of churned spend"]
    figures += [f"| {t['customers']:,} | {t['churn_rate_pct']:.1f}% |" for _, t in tiers.iterrows()]
    folds = committed["auc"].filter(like="fold_").mean(axis=1)
    figures += [f"| {folds[m]:.3f} |" for m in modeling_audit.MODELS]
    readme = " ".join((cfg.ROOT / "README.md").read_text(encoding="utf-8").split())
    assert [f for f in figures if f not in readme] == []
    assert d10["recall"] == d15["recall"] == 1


# ------------------------------------------------------------------------- raw integrity
@needs_raw
def test_raw_sha256():
    assert bt.sha256_file(cfg.RAW_CSV) == cfg.EXPECTED_SHA256


def test_raw_shape_and_schema(raw):
    assert raw.shape == (N_ROWS, 12)
    assert list(raw.columns) == cfg.EXPECTED_COLUMNS


def test_raw_no_nulls_no_duplicates(raw):
    assert int(raw.isna().sum().sum()) == 0
    assert int(raw.duplicated().sum()) == 0


def test_raw_userid_sequential(raw):
    assert (raw["UserID"].to_numpy() == np.arange(1, N_ROWS + 1)).all()


def test_validate_raw_passes(raw):
    bt.validate_raw(raw)  # raises IntegrityError on any violation


# ----------------------------------------------------------------------- checksum targets
def test_overall_churn(raw):
    assert int(raw["Churn"].sum()) == N_CHURNED
    assert churn_pct(raw, raw.index) == pytest.approx(47.35, abs=PCT_TOL)


def test_total_spend(raw):
    assert int(raw["TotalExpenditure"].sum()) == 8_726_765


def test_tenure_gt20(raw):
    mask = raw["Tenure"] > 20
    assert int(mask.sum()) == 11_460
    assert churn_pct(raw, mask) == pytest.approx(54.41, abs=PCT_TOL)


def test_tenure_cliff_23_to_24(raw):
    assert churn_pct(raw, raw["Tenure"] == 23) == pytest.approx(30.49, abs=PCT_TOL)
    assert churn_pct(raw, raw["Tenure"] == 24) == pytest.approx(54.44, abs=PCT_TOL)


def test_delay_11_15_false_positives(raw):
    mask = raw["BillingDelay"].between(11, 15)
    assert int(mask.sum()) == 2_053
    assert int((mask & (raw["Churn"] == 0)).sum()) == 1_858
    assert churn_pct(raw, mask) == pytest.approx(9.50, abs=PCT_TOL)


def test_critical_rule_flagged_and_spend(raw):
    mask = (raw["BillingDelay"] > 15) & (raw["SupportCalls"] >= 5)
    assert int(mask.sum()) == 6_404
    assert int(raw.loc[mask & (raw["Churn"] == 1), "TotalExpenditure"].sum()) == 3_034_508


def test_zero_churn_cells(raw):
    b, s, u = raw["BillingDelay"], raw["SupportCalls"], raw["ServiceUsageRate"]
    cell_a = (b <= 15) & (u >= 6)
    cell_b = b.between(16, 20) & (s <= 4) & (u >= 6)
    assert int(cell_a.sum()) == 4_986 and int(raw.loc[cell_a, "Churn"].sum()) == 0
    assert int(cell_b.sum()) == 691 and int(raw.loc[cell_b, "Churn"].sum()) == 0


def test_full_churn_cells(raw):
    b, s, t = raw["BillingDelay"], raw["SupportCalls"], raw["Tenure"]
    cell = b.between(16, 20) & s.between(5, 10) & (t >= 24)
    assert int(cell.sum()) == 1_584 and int(raw.loc[cell, "Churn"].sum()) == 1_584
    crit_24 = (b > 15) & (s >= 5) & (t >= 24)
    assert int(crit_24.sum()) == 4_825 and int(raw.loc[crit_24, "Churn"].sum()) == 4_825


def test_or_rule_has_full_recall(raw):
    flag = (raw["BillingDelay"] > 15) | (raw["ServiceUsageRate"] < 6)
    assert int(raw.loc[flag, "Churn"].sum()) == N_CHURNED


def test_sex_gap(raw):
    assert churn_pct(raw, raw["Sex"] == "Female") == pytest.approx(54.54, abs=PCT_TOL)
    assert churn_pct(raw, raw["Sex"] == "Male") == pytest.approx(39.13, abs=PCT_TOL)


# ------------------------------------------------------------------------ derived columns
def test_risk_tier_partition(df):
    counts = df["risk_tier"].value_counts().to_dict()
    assert counts == {"Critical": 6_404, "High": 4_703, "Watch": 1_612, "Low": 3_374}
    churned = df.groupby("risk_tier")["Churn"].sum().to_dict()
    assert churned == {"Critical": 5_598, "High": 2_022, "Watch": 0, "Low": 0}


def test_risk_tier_matches_rule_flags(df):
    assert ((df["risk_tier"] == "Critical") == (df["rule_d_gt15_and_s_ge5"] == 1)).all()
    at_risk = df["risk_tier"].isin(cfg.AT_RISK_TIERS)
    assert (at_risk == (df["rule_d_gt15_or_u_lt6"] == 1)).all()


def test_risk_tier_never_uses_sex(df):
    for _, _, expr, _, _ in cfg.RISK_TIERS:
        assert expr is None or "Sex" not in expr


def test_tenure_bands_isolate_month_24(df):
    assert df.loc[df["Tenure"] == 23, "tenure_band"].unique().tolist() == ["12-23"]
    assert df.loc[df["Tenure"] == 24, "tenure_band"].unique().tolist() == ["24-35"]
    assert df.loc[df["Tenure"] == 24, "tenure_cliff_band"].unique().tolist() == ["24-60"]


def test_usage_pct_definition(df):
    expected = df["ServiceUsageRate"] / 30 * 100
    assert np.allclose(df["usage_pct"], expected, atol=1e-4)
    assert df["low_usage_flag"].equals((df["ServiceUsageRate"] < 6).astype(int))


def test_no_engagement_composite(tables):
    """A composite engagement score was deliberately not built (the data has no such field)."""
    assert not [c for c in tables["fact_customers"].columns if "engagement" in c.lower()]


# ------------------------------------------------------------------------- export tables
def test_fact_shape(tables):
    fact = tables["fact_customers"]
    assert len(fact) == N_ROWS
    assert fact["UserID"].is_unique
    assert "PlanType" not in fact.columns and "AgreementDuration" not in fact.columns


def test_dim_plan_referential_integrity(tables, raw):
    dim, fact = tables["dim_plan"], tables["fact_customers"]
    assert len(dim) == 9 and dim["plan_key"].is_unique
    assert set(fact["plan_key"]) <= set(dim["plan_key"])
    rebuilt = fact[["UserID", "plan_key"]].merge(dim, on="plan_key", how="left")
    rebuilt = rebuilt.sort_values("UserID").reset_index(drop=True)
    assert (rebuilt["PlanType"].to_numpy() == raw["PlanType"].to_numpy()).all()
    assert (rebuilt["AgreementDuration"].to_numpy() == raw["AgreementDuration"].to_numpy()).all()


def test_threshold_summary_consistency(tables):
    ts = tables["threshold_summary"]
    assert len(ts) == len(cfg.RULES)
    assert (ts["tp"] + ts["fp"] == ts["flagged"]).all()
    assert (ts["tp"] + ts["fn"] == N_CHURNED).all()
    assert (ts["tp"] + ts["fp"] + ts["fn"] + ts["tn"] == N_ROWS).all()
    row = ts.set_index("rule_id").loc["d_gt15_and_s_ge5"]
    assert row["flagged"] == 6_404 and row["churned_spend_captured"] == 3_034_508
    assert ts.set_index("rule_id").loc["d_11_15", "fp"] == 1_858


def test_interaction_matrix_totals(tables):
    im = tables["interaction_matrix"]
    assert len(im) == 16
    assert im["customers"].sum() == N_ROWS and im["churned"].sum() == N_CHURNED


def test_grid_summary(tables):
    gs = tables["audit/grid_summary"].set_index("scheme")
    assert gs.loc["4 delay bands", ["cells_nonempty", "all_or_nothing_cells"]].tolist() == [32, 15]
    assert gs.loc["3 delay bands", ["cells_nonempty", "all_or_nothing_cells"]].tolist() == [24, 11]
    assert (gs["rows_in_all_or_nothing"] == 10_812).all()


def test_kpi_checksums(tables):
    k = tables["audit/kpi_checksums"].set_index("measure")["expected_value"]
    assert k["Customers"] == N_ROWS and k["Churned Customers"] == N_CHURNED
    assert k["Churn Rate %"] == pytest.approx(47.35, abs=PCT_TOL)
    assert k["Critical Churned Spend"] == 3_034_508
    assert k["At-Risk Churn Recall %"] == 100


AUDIT_TABLES = ["tenure_binnings", "step_profile", "largest_steps", "grid_cells", "grid_summary",
                "correlations", "segment_churn", "risk_tier_summary", "tier_subsegments",
                "kpi_checksums"]


@pytest.mark.parametrize("name", bt.MAIN_TABLES + [f"audit/{t}" for t in AUDIT_TABLES])
def test_exports_match_fresh_build(tables, name):
    """On-disk CSVs must equal a fresh in-memory build (catches stale exports)."""
    assert set(tables) == set(bt.MAIN_TABLES) | {f"audit/{t}" for t in AUDIT_TABLES}
    on_disk = pd.read_csv(bt.output_path(name))
    pd.testing.assert_frame_equal(on_disk, tables[name].reset_index(drop=True),
                                  check_dtype=False, atol=1e-9)


# ----------------------------------------------------------------------------- SQL parity
def test_sql_overall_kpis(sql, raw):
    row = sql["overall_kpis"].iloc[0]
    assert row["customers"] == N_ROWS and row["churned"] == N_CHURNED
    assert row["total_spend"] == 8_726_765
    assert row["churned_spend"] == int(raw.loc[raw["Churn"] == 1, "TotalExpenditure"].sum())


def test_sql_churn_by_plan(sql, raw):
    py = raw.groupby(["PlanType", "AgreementDuration"])["Churn"].agg(["size", "sum"])
    for _, r in sql["churn_by_plan"].iterrows():
        assert py.loc[(r["PlanType"], r["AgreementDuration"])].tolist() == [r["customers"], r["churned"]]


def test_sql_segment_rollup(sql, tables):
    seg = tables["audit/segment_churn"].set_index(["dimension", "segment"])
    for _, r in sql["segment_rollup"].iterrows():
        py = seg.loc[(r["dimension"], r["segment"])]
        assert (py["customers"], py["churned"]) == (r["customers"], r["churned"])
        assert py["churn_rate_pct"] == pytest.approx(r["churn_rate_pct"], abs=1e-4)


def test_sql_tenure_cliff_window(sql):
    w = sql["tenure_cliff_window"].set_index("Tenure")["churn_rate_pct"]
    assert w[23] == pytest.approx(30.49, abs=PCT_TOL) and w[24] == pytest.approx(54.44, abs=PCT_TOL)


def test_sql_delay_11_15_false_positives(sql):
    row = sql["delay_11_15_false_positives"].iloc[0]
    assert row["flagged_by_gt10_not_gt15"] == 2_053 and row["false_positives"] == 1_858


def test_sql_delay_low_band_by_usage(sql, tables):
    im = tables["interaction_matrix"]
    py = im.groupby(["delay_band", "usage_group"])[["customers", "churned"]].sum()
    block = sql["delay_low_band_by_usage"]
    assert len(block) == 4
    for _, r in block.iterrows():
        assert py.loc[(r["delay_band"], r["usage_group"])].tolist() == [r["customers"], r["churned"]]


def test_sql_rule_confusion(sql, tables):
    ts = tables["threshold_summary"].set_index("rule_id")
    for _, r in sql["rule_confusion"].iterrows():
        py = ts.loc[r["rule_id"]]
        assert [py[c] for c in ["flagged", "tp", "fp", "fn"]] == [r[c] for c in ["flagged", "tp", "fp", "fn"]]
        assert py["churned_spend_captured"] == r["churned_spend_captured"]
        assert py["precision"] == pytest.approx(r["precision"], abs=1e-4)


def test_sql_risk_tier_spend(sql, tables):
    py = tables["audit/risk_tier_summary"].set_index("risk_tier")
    for _, r in sql["risk_tier_spend_concentration"].iterrows():
        p = py.loc[r["risk_tier"]]
        assert [p["customers"], p["churned"], p["total_spend"], p["churned_spend"]] == \
               [r["customers"], r["churned"], r["total_spend"], r["churned_spend"]]
    assert sql["risk_tier_spend_concentration"]["cumulative_churned_spend_pct"].iloc[1] == 100


def test_sql_spend_deciles(sql):
    d = sql["spend_decile_risk"]
    assert d["customers"].sum() == N_ROWS and d["at_risk_customers"].sum() == 11_107


@needs_raw
def test_sql_ntile_matches_spend_decile_column():
    """The fact table's spend_decile (Python) must equal DuckDB's NTILE(10) row for row."""
    con = run_sql.connect()
    con.execute(run_sql.parse_blocks(cfg.SQL_FILE.read_text(encoding="utf-8"))["setup"])
    mismatches = con.execute(
        "SELECT count_if(spend_decile <> sql_decile) FROM ("
        "  SELECT spend_decile, NTILE(10) OVER (ORDER BY TotalExpenditure DESC, UserID) AS sql_decile"
        "  FROM fact_customers)"
    ).fetchone()[0]
    con.close()
    assert mismatches == 0


def test_sql_retention_list_matches_python(sql, tables):
    fact = tables["fact_customers"]
    top = fact[(fact["spend_decile"] == 1) & fact["risk_tier"].isin(cfg.AT_RISK_TIERS)]
    top = top.sort_values(["risk_tier_rank", "TotalExpenditure", "UserID"],
                          ascending=[True, False, True]).head(50)
    assert sql["retention_target_list"]["UserID"].tolist() == top["UserID"].tolist()


@needs_raw
def test_sql_rule_expressions_match_flags():
    """Every config rule's SQL expression must reproduce its Python-built 0/1 flag."""
    con = run_sql.connect()
    con.execute(run_sql.parse_blocks(cfg.SQL_FILE.read_text(encoding="utf-8"))["setup"])
    for rule_id, _, _, _, sql_expr in cfg.RULES:
        mismatches = con.execute(
            f"SELECT count_if(({sql_expr}) <> (rule_{rule_id} = 1)) FROM fact_customers"
        ).fetchone()[0]
        assert mismatches == 0, rule_id
    con.close()


# ------------------------------------------------------------------------- model audit
def test_model_audit_reproduces_exports(df):
    """Docs cite audit/lr_*.csv; a fresh CV run must reproduce them to 4 decimals."""
    auc, coefs = modeling_audit.run_audit(df)
    pd.testing.assert_frame_equal(pd.read_csv(cfg.AUDIT_DIR / "lr_coefficients.csv"), coefs,
                                  check_dtype=False, atol=1e-3)
    exported = pd.read_csv(cfg.AUDIT_DIR / "lr_cv_auc.csv")
    assert auc["model"].tolist() == exported["model"].tolist()
    assert np.allclose(auc["mean_auc"].astype(float), exported["mean_auc"], atol=1e-4)
    by = auc.set_index("model")["mean_auc"]
    full, f4, f5 = (by[m] for m in modeling_audit.MODELS)
    assert f5 > f4 > full > 0.85  # step flags beat the raw linear model


def test_flag_cut_points_hold_in_every_fold(df):
    """Picking the cut points from training rows only must give the ones the flags use."""
    cuts = modeling_audit.cut_points_by_fold(df)
    assert len(cuts) == cfg.CV_FOLDS * len(modeling_audit.FLAG_CUTS)
    assert cuts["same"].all()
    exported = pd.read_csv(cfg.AUDIT_DIR / "lr_cut_points.csv", dtype={"cut_picked": str, "cut_used": str})
    pd.testing.assert_frame_equal(exported, cuts, check_dtype=False)


# --------------------------------------------------------------------- raw left untouched
def test_raw_still_verifies_after_build(tables):
    assert bt.sha256_file(cfg.RAW_CSV) == cfg.EXPECTED_SHA256
