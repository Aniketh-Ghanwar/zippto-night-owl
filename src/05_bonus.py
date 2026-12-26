"""
Zippto Night Owl - Step 5: bonus analyses
==========================================
Run from the repo root:  python src/05_bonus.py

BONUS 1 - Do night users order more during the day too?
  (a) causal: day orders per user, treatment vs control (the experiment answers
      this without selection bias)
  (b) descriptive: night-active vs day-only customers (selection-biased, labelled as such)
  (c) pre/post view: day orders per week before vs after launch, night-active vs not

BONUS 2 - 4-week night demand forecast
  Nightly night-order counts (56 nights since launch), linear trend + day-of-week
  seasonality via OLS. Last 14 nights held out for honest error metrics, then the
  model is refit on all 56 nights to forecast the next 28.

Outputs: outputs/spillover_results.csv, outputs/night_forecast.csv,
         outputs/bonus_summary.json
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

# ================================================================== BONUS 1: spillover
print("BONUS 1: do night users order more during the day too?")
per_user = con.execute("""
WITH pu AS (
    SELECT customer_id,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND NOT is_night THEN 1 ELSE 0 END) AS day_orders,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND NOT is_night THEN gmv ELSE 0 END) AS day_gmv,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND is_night THEN 1 ELSE 0 END) AS night_orders,
           SUM(CASE WHEN NOT since_launch AND status = 'DELIVERED' THEN 1 ELSE 0 END) AS pre_day_orders
    FROM read_parquet('data/clean/orders.parquet')
    GROUP BY customer_id
)
SELECT e.experiment_group AS grp, p.*
FROM read_parquet('data/clean/experiment.parquet') e
LEFT JOIN pu p USING (customer_id)
""").fetchdf()
per_user[["day_orders", "day_gmv", "night_orders", "pre_day_orders"]] = (
    per_user[["day_orders", "day_gmv", "night_orders", "pre_day_orders"]].fillna(0))
per_user["night_active"] = per_user["night_orders"] > 0

rows = []
t = per_user[per_user["grp"] == "free_delivery"]
c = per_user[per_user["grp"] == "control"]
tt = stats.ttest_ind(t["day_orders"], c["day_orders"], equal_var=False)
boot = np.array([t["day_orders"].sample(len(t), replace=True, random_state=i).mean()
                 - c["day_orders"].sample(len(c), replace=True, random_state=i).mean()
                 for i in range(1000)])
rows.append({"view": "causal (experiment)", "metric": "day orders per user since launch",
             "control": round(c["day_orders"].mean(), 3), "treatment": round(t["day_orders"].mean(), 3),
             "diff": round(t["day_orders"].mean() - c["day_orders"].mean(), 3),
             "ci95": f"[{np.percentile(boot, 2.5):.3f}, {np.percentile(boot, 97.5):.3f}]",
             "p": round(tt.pvalue, 3)})
# day GMV and AOV by group
rows.append({"view": "causal (experiment)", "metric": "day GMV per user since launch (Rs)",
             "control": round(c["day_gmv"].mean(), 0), "treatment": round(t["day_gmv"].mean(), 0),
             "diff": round(t["day_gmv"].mean() - c["day_gmv"].mean(), 0), "ci95": "", "p": None})
rows.append({"view": "causal (experiment)", "metric": "day AOV (aggregate, Rs)",
             "control": round(c["day_gmv"].sum() / c["day_orders"].sum(), 2),
             "treatment": round(t["day_gmv"].sum() / t["day_orders"].sum(), 2),
             "diff": round(t["day_gmv"].sum() / t["day_orders"].sum() - c["day_gmv"].sum() / c["day_orders"].sum(), 2),
             "ci95": "", "p": None})

na = per_user[per_user["night_active"]]
dn = per_user[~per_user["night_active"]]
rows.append({"view": "descriptive (selection-biased)", "metric": "day orders per user since launch",
             "control": round(dn["day_orders"].mean(), 3), "treatment": round(na["day_orders"].mean(), 3),
             "diff": round(na["day_orders"].mean() - dn["day_orders"].mean(), 3), "ci95": "",
             "p": None, "note": "night-active users order more in the day too, but heavier users self-select into night"})
# pre/post day ordering for the two user types (8 weeks each side)
pp = con.execute("""
WITH pu AS (
    SELECT customer_id,
           SUM(CASE WHEN NOT since_launch AND status = 'DELIVERED' THEN 1 ELSE 0 END) / 8.0 AS day_per_wk_pre,
           SUM(CASE WHEN since_launch AND status = 'DELIVERED' AND NOT is_night THEN 1 ELSE 0 END) / 8.0 AS day_per_wk_post,
           MAX(CASE WHEN since_launch AND is_night THEN 1 ELSE 0 END) AS night_active
    FROM read_parquet('data/clean/orders.parquet')
    GROUP BY customer_id
)
SELECT night_active,
       AVG(day_per_wk_pre)  AS day_orders_per_week_pre,
       AVG(day_per_wk_post) AS day_orders_per_week_post
FROM pu GROUP BY night_active
""").fetchdf()
for _, r in pp.iterrows():
    rows.append({"view": "pre/post (descriptive)", "metric": f"day orders per week, night_active={int(r['night_active'])}",
                 "control": round(r["day_orders_per_week_pre"], 3), "treatment": round(r["day_orders_per_week_post"], 3),
                 "diff": round(r["day_orders_per_week_post"] - r["day_orders_per_week_pre"], 3), "ci95": "", "p": None})
spill = pd.DataFrame(rows)
spill.to_csv(OUT / "spillover_results.csv", index=False)
print(spill.to_string(index=False))

# ================================================================== BONUS 2: forecast
print("\nBONUS 2: 4-week night demand forecast")
nights = con.execute("""
SELECT date, COUNT(*) AS night_orders
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND is_night
GROUP BY date ORDER BY date
""").fetchdf()
nights["date"] = pd.to_datetime(nights["date"])
nights["t"] = np.arange(len(nights))
nights["dow"] = nights["date"].dt.dayofweek          # 0 = Monday


def design_matrix(df):
    X = [np.ones(len(df)), df["t"]]
    for d in range(1, 7):                             # day-of-week dummies (Mon = base)
        X.append((df["dow"] == d).astype(float))
    return np.column_stack(X)


def fit_ols(df):
    X = design_matrix(df)
    y = df["night_orders"].values
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    return beta, resid.std(ddof=X.shape[1])


# ---- honest holdout: fit on nights 1-42, score on the last 14
train = nights.iloc[:-14]
test = nights.iloc[-14:]
beta, sigma = fit_ols(train)
pred_test = design_matrix(test) @ beta
mae = np.abs(pred_test - test["night_orders"].values).mean()
mape = 100 * np.abs((pred_test - test["night_orders"].values) / test["night_orders"].values).mean()
print(f"holdout (last 14 nights): MAE = {mae:.1f} orders, MAPE = {mape:.1f}%")

# ---- refit on all 56 nights and forecast the next 28
beta, sigma = fit_ols(nights)
fut = pd.DataFrame({"date": pd.date_range(nights["date"].max() + pd.Timedelta(days=1), periods=28)})
fut["t"] = np.arange(len(nights), len(nights) + 28)
fut["dow"] = fut["date"].dt.dayofweek
fut["forecast"] = design_matrix(fut) @ beta
fut["lo95"] = fut["forecast"] - 1.96 * sigma
fut["hi95"] = fut["forecast"] + 1.96 * sigma
fitted = nights.copy()
fitted["fitted"] = design_matrix(nights) @ beta

out = pd.concat([
    fitted.assign(kind="actual")[["date", "kind", "night_orders", "fitted"]]
          .rename(columns={"night_orders": "value"}),
    fut.assign(kind="forecast", value=np.nan)[["date", "kind", "value", "forecast", "lo95", "hi95"]],
], ignore_index=True)
out.to_csv(OUT / "night_forecast.csv", index=False)

hist_avg = nights["night_orders"].mean()
fc_avg = fut["forecast"].mean()
fc_week = fut.groupby(pd.Grouper(key="date", freq="W-SUN", label="right", closed="right")).agg(
    forecast=("forecast", "sum"), lo=("lo95", "sum"), hi=("hi95", "sum")).reset_index()
print("\nweekly forecast (night orders):")
print(fc_week.to_string(index=False))

# breakeven context for the forecast (numbers from the margin analysis)
STORE_COST_PER_NIGHT = 16 * 2300        # 16 night-enabled stores x Rs 2,300
VAR_MARGIN_PER_ORDER = 48.71            # net revenue - rider - packaging, before the fixed store cost
breakeven = STORE_COST_PER_NIGHT / VAR_MARGIN_PER_ORDER
summary = {
    "spillover": {
        "day_orders_per_user_treatment": float(t["day_orders"].mean()),
        "day_orders_per_user_control": float(c["day_orders"].mean()),
        "spillover_p": float(tt.pvalue),
        "night_active_day_orders_per_user": float(na["day_orders"].mean()),
        "day_only_day_orders_per_user": float(dn["day_orders"].mean()),
    },
    "forecast": {
        "nights_of_history": int(len(nights)),
        "holdout_mae": float(mae), "holdout_mape_pct": float(mape),
        "history_avg_night_orders": float(hist_avg),
        "forecast_avg_night_orders": float(fc_avg),
        "forecast_total_4wk": float(fut["forecast"].sum()),
        "forecast_total_lo": float(fut["lo95"].sum()),
        "forecast_total_hi": float(fut["hi95"].sum()),
        "breakeven_orders_per_night": float(breakeven),
        "trend_slope_per_night": float(beta[1]),
        "sigma": float(sigma),
    },
}
(OUT / "bonus_summary.json").write_text(json.dumps(summary, indent=2))
print(f"\nHistory avg {hist_avg:.0f} night orders/night; forecast avg {fc_avg:.0f}; "
      f"breakeven {breakeven:.0f} (Rs 36,800 fixed per night / Rs 48.71 variable margin)")
print("Saved: outputs/spillover_results.csv, outputs/night_forecast.csv, outputs/bonus_summary.json")
