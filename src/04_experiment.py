"""
Zippto Night Owl - Step 4: experiment readout (M4)
====================================================
Run from the repo root:  python src/04_experiment.py

Free night delivery (free_delivery) vs control, since launch (week 9+).

  A. Randomisation checks - is the split 50/50 and were the groups similar
     BEFORE the launch? (city mix, signup cohort, pre-launch order frequency,
     pre-launch GMV per user, pre-launch AOV)
  B. Treatment integrity - did the fee waiver actually reach treatment night orders?
  C. Effects since launch - night conversion, night orders/user, night AOV,
     day orders/user (spillover), night cancellation, margin per assigned user.
     Two-proportion z-tests, Welch t-tests, Mann-Whitney U, bootstrap CIs.
  D. Novelty effect - weekly lift across weeks 9-16: does the effect fade?

Outputs: outputs/experiment_results.csv, outputs/experiment_weekly.csv,
         outputs/experiment_summary.json
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
con = duckdb.connect()
RNG = np.random.default_rng(42)

# ------------------------------------------------------------------ per-user frame
# one row per assigned customer: pre-launch behaviour + since-launch outcomes
per_user = con.execute("""
WITH ord AS (
    SELECT customer_id, since_launch, is_night, status, gmv, discount, delivery_fee,
           net_revenue, rider_cost, packaging_cost, week_num
    FROM read_parquet('data/clean/orders.parquet')
),
per_user_orders AS (
    SELECT customer_id,
           -- pre-launch (weeks 1-8)
           SUM(CASE WHEN NOT since_launch THEN 1 ELSE 0 END) AS pre_orders,
           SUM(CASE WHEN NOT since_launch THEN gmv ELSE 0 END) AS pre_gmv,
           -- since launch
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND is_night THEN 1 ELSE 0 END) AS night_orders,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND NOT is_night THEN 1 ELSE 0 END) AS day_orders,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND is_night THEN gmv ELSE 0 END) AS night_gmv,
           SUM(CASE WHEN since_launch AND status = 'CANCELLED' AND is_night THEN 1 ELSE 0 END) AS night_cancelled,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND is_night
               THEN net_revenue - rider_cost - packaging_cost ELSE 0 END) AS night_variable_margin,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND NOT is_night
               THEN net_revenue - rider_cost - packaging_cost ELSE 0 END) AS day_variable_margin
    FROM ord
    GROUP BY customer_id
)
SELECT e.customer_id, e.experiment_group AS grp, c.city, c.signup_date, p.*
FROM read_parquet('data/clean/experiment.parquet') e
JOIN read_parquet('data/clean/customers.parquet') c USING (customer_id)
LEFT JOIN per_user_orders p USING (customer_id)
""").fetchdf()
# DuckDB parallel joins/GROUP BYs do not guarantee row order across runs, and the
# bootstrap resamples by POSITION - so pin the row order to make CIs reproducible.
per_user = per_user.sort_values("customer_id").reset_index(drop=True)
for col in ["pre_orders", "pre_gmv", "night_orders", "day_orders", "night_gmv",
            "night_cancelled", "night_variable_margin", "day_variable_margin"]:
    per_user[col] = per_user[col].fillna(0)

t = per_user[per_user["grp"] == "free_delivery"]
c = per_user[per_user["grp"] == "control"]
results = []


def add(section, metric, control, treatment, diff, ci_low=None, ci_high=None, p=None, test="", note=""):
    results.append({
        "section": section, "metric": metric,
        "control": round(control, 4) if isinstance(control, float) else control,
        "treatment": round(treatment, 4) if isinstance(treatment, float) else treatment,
        "diff": round(diff, 4) if isinstance(diff, float) else diff,
        "ci_low": round(ci_low, 4) if ci_low is not None else None,
        "ci_high": round(ci_high, 4) if ci_high is not None else None,
        "p_value": round(p, 5) if p is not None else None,
        "test": test, "note": note,
    })


def boot_ci_diff(x_t, x_c, n=2000):
    """Bootstrap CI for mean(treatment) - mean(control)."""
    diffs = np.empty(n)
    for i in range(n):
        dt = x_t[RNG.integers(0, len(x_t), len(x_t))]
        dc = x_c[RNG.integers(0, len(x_c), len(x_c))]
        diffs[i] = dt.mean() - dc.mean()
    return np.percentile(diffs, [2.5, 97.5])


print("A. RANDOMISATION CHECKS")
# A1. split ratio (SRM check)
chi2_srm = stats.chisquare([len(t), len(c)], f_exp=[len(per_user) / 2] * 2)
add("A. randomisation", "assigned users (SRM check vs 50/50)", len(c), len(t), len(t) - len(c),
    p=chi2_srm.pvalue, test="chi-square goodness of fit", note="p > 0.05 means the 50/50 split is consistent with design")
# A2. city mix
ct_city = pd.crosstab(per_user["grp"], per_user["city"])
chi2_city = stats.chi2_contingency(ct_city)
add("A. randomisation", "city mix (4 cities)", "see note", "see note", 0.0,
    p=chi2_city.pvalue, test="chi-square on 2x4 table", note=f"p = {chi2_city.pvalue:.3f}")
# A3. signup cohort mix
per_user["signup_month"] = per_user["signup_date"].str[:7]
ct_sig = pd.crosstab(per_user["grp"], per_user["signup_month"])
chi2_sig = stats.chi2_contingency(ct_sig)
add("A. randomisation", "signup month mix", "see note", "see note", 0.0,
    p=chi2_sig.pvalue, test="chi-square on 2x18 table", note=f"p = {chi2_sig.pvalue:.3f}")
# A4. pre-launch orders per user
tt_pre = stats.ttest_ind(t["pre_orders"], c["pre_orders"], equal_var=False)
mw_pre = stats.mannwhitneyu(t["pre_orders"], c["pre_orders"])
add("A. randomisation", "pre-launch orders per user", c["pre_orders"].mean(), t["pre_orders"].mean(),
    t["pre_orders"].mean() - c["pre_orders"].mean(), p=tt_pre.pvalue, test="Welch t (+ MW U)")
# A5. pre-launch GMV per user
tt_preg = stats.ttest_ind(t["pre_gmv"], c["pre_gmv"], equal_var=False)
add("A. randomisation", "pre-launch GMV per user", c["pre_gmv"].mean(), t["pre_gmv"].mean(),
    t["pre_gmv"].mean() - c["pre_gmv"].mean(), p=tt_preg.pvalue, test="Welch t")
# A6. pre-launch AOV
pre_aov_t = t["pre_gmv"].sum() / t["pre_orders"].sum()
pre_aov_c = c["pre_gmv"].sum() / c["pre_orders"].sum()
add("A. randomisation", "pre-launch AOV (aggregate)", pre_aov_c, pre_aov_t, pre_aov_t - pre_aov_c, test="descriptive")

print("B. TREATMENT INTEGRITY")
integrity = con.execute("""
SELECT experiment_group AS grp,
       COUNT(*) AS night_orders,
       SUM(CASE WHEN (experiment_group = 'free_delivery' AND delivery_fee = 0)
                 OR (experiment_group = 'control' AND delivery_fee = 25) THEN 1 ELSE 0 END) AS fee_as_designed
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch AND is_night
GROUP BY 1
ORDER BY 1
""").fetchdf()
for _, row in integrity.iterrows():
    share = 100 * row["fee_as_designed"] / row["night_orders"]
    add("B. integrity", f"{row['grp']}: night orders with fee as designed",
        None, None, share, note=f"{int(row['fee_as_designed']):,} of {int(row['night_orders']):,}")

print("C. EFFECTS SINCE LAUNCH")


def two_prop(success_t, n_t, success_c, n_c):
    p_pool = (success_t + success_c) / (n_t + n_c)
    se = np.sqrt(p_pool * (1 - p_pool) * (1 / n_t + 1 / n_c))
    z = (success_t / n_t - success_c / n_c) / se
    pval = 2 * (1 - stats.norm.cdf(abs(z)))
    diff = success_t / n_t - success_c / n_c
    se_diff = np.sqrt((success_t / n_t) * (1 - success_t / n_t) / n_t
                      + (success_c / n_c) * (1 - success_c / n_c) / n_c)
    return diff, diff - 1.96 * se_diff, diff + 1.96 * se_diff, pval, z


# C1. night conversion: % of assigned users with >= 1 night order
conv_t = (t["night_orders"] > 0).sum(); conv_c = (c["night_orders"] > 0).sum()
diff, lo, hi, p, z = two_prop(conv_t, len(t), conv_c, len(c))
add("C. effects", "night conversion (share of users with >=1 night order)",
    100 * conv_c / len(c), 100 * conv_t / len(t), 100 * diff,
    100 * lo, 100 * hi, p, "two-proportion z-test")
# C2. night orders per user
tt_n = stats.ttest_ind(t["night_orders"], c["night_orders"], equal_var=False)
mw_n = stats.mannwhitneyu(t["night_orders"], c["night_orders"])
lo_b, hi_b = boot_ci_diff(t["night_orders"].values, c["night_orders"].values)
rate_t = t["night_orders"].mean(); rate_c = c["night_orders"].mean()
lift = 100 * (rate_t - rate_c) / rate_c
add("C. effects", "night orders per assigned user", rate_c, rate_t, rate_t - rate_c,
    lo_b, hi_b, tt_n.pvalue, "Welch t + Mann-Whitney U + bootstrap CI",
    note=f"relative lift +{lift:.1f}%")
# C3. night AOV (orders with gmv>0)
aov_t = t["night_gmv"].sum() / t["night_orders"].sum()
aov_c = c["night_gmv"].sum() / c["night_orders"].sum()
add("C. effects", "night AOV (aggregate over night orders)", aov_c, aov_t, aov_t - aov_c, test="descriptive")
# C4. day orders per user (spillover onto the day business)
tt_d = stats.ttest_ind(t["day_orders"], c["day_orders"], equal_var=False)
lo_d, hi_d = boot_ci_diff(t["day_orders"].values, c["day_orders"].values)
add("C. effects", "day orders per assigned user (spillover)", c["day_orders"].mean(), t["day_orders"].mean(),
    t["day_orders"].mean() - c["day_orders"].mean(), lo_d, hi_d, tt_d.pvalue, "Welch t + bootstrap CI")
# C5. total orders per user
tot_t = t["night_orders"].mean() + t["day_orders"].mean()
tot_c = c["night_orders"].mean() + c["day_orders"].mean()
lo_tot, hi_tot = boot_ci_diff((t["night_orders"] + t["day_orders"]).values, (c["night_orders"] + c["day_orders"]).values)
add("C. effects", "total orders per assigned user", tot_c, tot_t, tot_t - tot_c, lo_tot, hi_tot, test="bootstrap CI")
# C6. night cancellation rate (all night order rows incl. cancelled)
add("C. effects", "night cancellation rate",
    100 * c["night_cancelled"].sum() / (c["night_cancelled"].sum() + c["night_orders"].sum()),
    100 * t["night_cancelled"].sum() / (t["night_cancelled"].sum() + t["night_orders"].sum()),
    0.0, test="descriptive")
# C7. margin per assigned user - night variable margin (fixed store cost identical for both groups)
mv_t = t["night_variable_margin"].mean(); mv_c = c["night_variable_margin"].mean()
lo_m, hi_m = boot_ci_diff(t["night_variable_margin"].values, c["night_variable_margin"].values)
tt_m = stats.ttest_ind(t["night_variable_margin"], c["night_variable_margin"], equal_var=False)
add("C. effects", "night variable margin per assigned user (Rs)", mv_c, mv_t, mv_t - mv_c,
    lo_m, hi_m, tt_m.pvalue, "Welch t + bootstrap CI",
    note="net revenue - rider - packaging; fixed night store cost is the same pool for both groups")
# C8. total (night+day) variable margin per assigned user
tv_t = (t["night_variable_margin"] + t["day_variable_margin"]).mean()
tv_c = (c["night_variable_margin"] + c["day_variable_margin"]).mean()
lo_tv, hi_tv = boot_ci_diff((t["night_variable_margin"] + t["day_variable_margin"]).values,
                            (c["night_variable_margin"] + c["day_variable_margin"]).values)
tt_tv = stats.ttest_ind(t["night_variable_margin"] + t["day_variable_margin"],
                        c["night_variable_margin"] + c["day_variable_margin"], equal_var=False)
add("C. effects", "total variable margin per assigned user (Rs)", tv_c, tv_t, tv_t - tv_c,
    lo_tv, hi_tv, tt_tv.pvalue, "Welch t + bootstrap CI", note="night + day, since launch")

print("D. NOVELTY EFFECT (weekly lift, weeks 9-16)")
# weekly night orders per ASSIGNED user (same denominator as Q12, so weekly lifts
# average to the overall +14.9%). Denominator = everyone assigned to the group,
# including users who never ordered at night.
weekly = con.execute("""
WITH night_week AS (
    SELECT e.experiment_group AS grp, o.week_num, COUNT(*) AS night_orders
    FROM read_parquet('data/clean/orders.parquet') o
    JOIN read_parquet('data/clean/experiment.parquet') e USING (customer_id)
    WHERE o.status = 'DELIVERED' AND o.since_launch AND o.is_night
    GROUP BY 1, 2
),
grp AS (
    SELECT experiment_group AS grp, COUNT(*) AS users
    FROM read_parquet('data/clean/experiment.parquet') GROUP BY 1
),
weeks AS (SELECT unnest(generate_series(9, 16)) AS week_num)
SELECT w.week_num, g.grp,
       COALESCE(nw.night_orders, 0) AS night_orders,
       g.users,
       COALESCE(nw.night_orders, 0) / g.users AS night_orders_per_user
FROM weeks w CROSS JOIN grp g
LEFT JOIN night_week nw ON nw.grp = g.grp AND nw.week_num = w.week_num
ORDER BY w.week_num, g.grp
""").fetchdf()
weekly.to_csv(OUT / "experiment_weekly.csv", index=False)
wk = weekly.pivot(index="week_num", columns="grp", values="night_orders_per_user").reset_index()
wk["lift_pct"] = 100 * (wk["free_delivery"] - wk["control"]) / wk["control"]
# per-week CI on the lift: Poisson rate SE for each group's night-orders-per-user rate
wk_lo, wk_hi = [], []
for _, row in wk.iterrows():
    nt_users = int(weekly[(weekly["grp"] == "free_delivery") & (weekly["week_num"] == row["week_num"])]["users"].iloc[0])
    ct_users = int(weekly[(weekly["grp"] == "control") & (weekly["week_num"] == row["week_num"])]["users"].iloc[0])
    rt, rc = row["free_delivery"], row["control"]
    se = np.sqrt(rt / nt_users + rc / ct_users)   # Poisson rate SE
    wk_lo.append(100 * (rt - rc - 1.96 * se) / rc)
    wk_hi.append(100 * (rt - rc + 1.96 * se) / rc)
wk["lift_ci_low"] = wk_lo
wk["lift_ci_high"] = wk_hi
wk.to_csv(OUT / "experiment_weekly_lift.csv", index=False)

# secondary view: intensity among ACTIVE night customers (orders per active user per week)
active = con.execute("""
WITH night_orders AS (
    SELECT o.customer_id, o.week_num
    FROM read_parquet('data/clean/orders.parquet') o
    JOIN read_parquet('data/clean/experiment.parquet') e USING (customer_id)
    WHERE o.status = 'DELIVERED' AND o.since_launch AND o.is_night
)
SELECT e.experiment_group AS grp, n.week_num,
       COUNT(*) AS night_orders,
       COUNT(DISTINCT n.customer_id) AS active_users,
       COUNT(*) * 1.0 / COUNT(DISTINCT n.customer_id) AS orders_per_active_user
FROM night_orders n
JOIN read_parquet('data/clean/experiment.parquet') e ON e.customer_id = n.customer_id
GROUP BY 1, 2
ORDER BY 2, 1
""").fetchdf()
active.to_csv(OUT / "experiment_weekly_active.csv", index=False)

# where does the lift come from? conversion x frequency decomposition
act_t = (t["night_orders"] > 0); act_c = (c["night_orders"] > 0)
add("C. effects", "night orders per ACTIVE night user (frequency)",
    c.loc[act_c, "night_orders"].mean(), t.loc[act_t, "night_orders"].mean(),
    t.loc[act_t, "night_orders"].mean() - c.loc[act_c, "night_orders"].mean(),
    test="descriptive", note="lift comes from frequency, not conversion (see conversion row)")

# first 2 weeks vs last 2 weeks
first2 = wk[wk["week_num"].isin([9, 10])]
last2 = wk[wk["week_num"].isin([15, 16])]
f_lift = 100 * (first2["free_delivery"].sum() - first2["control"].sum()) / first2["control"].sum()
l_lift = 100 * (last2["free_delivery"].sum() - last2["control"].sum()) / last2["control"].sum()
add("D. novelty", "lift weeks 9-10 (per-user rates pooled)", 0, 0, f_lift, test="pooled weekly rates")
add("D. novelty", "lift weeks 15-16 (per-user rates pooled)", 0, 0, l_lift, test="pooled weekly rates",
    note="lift shrinking over time = novelty effect; stable = durable behaviour change")

res_df = pd.DataFrame(results)
res_df.to_csv(OUT / "experiment_results.csv", index=False)
print(res_df.to_string(index=False))

summary = {
    "srm_p": float(chi2_srm.pvalue),
    "city_mix_p": float(chi2_city.pvalue),
    "signup_mix_p": float(chi2_sig.pvalue),
    "prelaunch_orders_p": float(tt_pre.pvalue),
    "prelaunch_gmv_p": float(tt_preg.pvalue),
    "night_conversion_control": 100 * conv_c / len(c),
    "night_conversion_treatment": 100 * conv_t / len(t),
    "night_conversion_diff_pp": 100 * diff,
    "night_conversion_p": float(p),
    "night_orders_per_user_control": float(rate_c),
    "night_orders_per_user_treatment": float(rate_t),
    "night_orders_lift_pct": float(lift),
    "night_orders_p": float(tt_n.pvalue),
    "night_orders_mw_p": float(mw_n.pvalue),
    "night_aov_control": float(aov_c),
    "night_aov_treatment": float(aov_t),
    "day_orders_per_user_control": float(c["day_orders"].mean()),
    "day_orders_per_user_treatment": float(t["day_orders"].mean()),
    "day_orders_p": float(tt_d.pvalue),
    "night_var_margin_per_user_control": float(mv_c),
    "night_var_margin_per_user_treatment": float(mv_t),
    "total_var_margin_per_user_control": float(tv_c),
    "total_var_margin_per_user_treatment": float(tv_t),
    "total_var_margin_diff": float(tv_t - tv_c),
    "lift_first2_pct": float(f_lift),
    "lift_last2_pct": float(l_lift),
}
(OUT / "experiment_summary.json").write_text(json.dumps(summary, indent=2))
print("\nSaved: outputs/experiment_results.csv, experiment_weekly(_lift).csv, experiment_summary.json")
