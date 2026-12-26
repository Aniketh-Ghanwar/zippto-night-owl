"""
Zippto Night Owl - Step 6: night business scenarios for the CFO memo
======================================================================
Run from the repo root:  python src/06_scenarios.py

The margin analysis says: a night ORDER is fine (Rs +48.71 variable margin
before the fixed store cost); the problem is the Rs 36,800-per-night fixed
store cost spread over too few orders (524/night vs 755 needed to break even).

This script prices 4 options on the SAME 8-week frame as the data, with every
assumption stated:
  S0  status quo     - free delivery for the treatment half, 16 night stores
  S1  charge Rs 25   - end the waiver; everyone behaves like the control group
                       (the control group IS the observed Rs-25 behaviour)
  S2  charge Rs 25 + consolidate Gurugram & Hyderabad to 2 night stores each
                       (12 night stores total; utilisation there doubles to
                       Bengaluru-like levels)
  S3  exit night in Gurugram & Hyderabad, keep Mumbai + Bengaluru at Rs 25
  S4  shut night delivery everywhere

Outputs: outputs/scenarios.csv, outputs/city_utilisation.csv, outputs/scenario_summary.json
"""
import json
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
con = duckdb.connect()

NIGHTS = 56
STORE_COST = 2300.0

# ------------------------------------------------------------------ observed building blocks
obs = con.execute("""
WITH night AS (
    SELECT city, experiment_group AS grp, net_revenue, rider_cost, packaging_cost, gmv, customer_id
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
),
city_night AS (
    SELECT city,
           COUNT(*)                             AS night_orders,
           SUM(net_revenue - rider_cost - packaging_cost) AS variable_margin
    FROM night GROUP BY city
),
control_city AS (
    SELECT city, COUNT(*) AS control_orders
    FROM night WHERE grp = 'control' GROUP BY city
),
repeat AS (
    SELECT COUNT(*) AS control_night_users,
           SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) AS control_repeat_users
    FROM (
        SELECT customer_id, COUNT(*) AS n
        FROM night WHERE grp = 'control'
        GROUP BY customer_id
    )
)
SELECT c.city, c.night_orders, c.variable_margin, k.control_orders,
       repeat.control_night_users, repeat.control_repeat_users
FROM city_night c
JOIN control_city k USING (city)
CROSS JOIN repeat
ORDER BY c.night_orders DESC
""").fetchdf()
tot = obs["night_orders"].sum()
tot_var = obs["variable_margin"].sum()
var_per_order = tot_var / tot
fee_now = con.execute("""
SELECT AVG(delivery_fee) AS f FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch AND is_night
""").fetchdf()["f"][0]
# what one night order earns at a Rs 25 fee (control behaviour) vs today's blended fee
var_per_order_25 = var_per_order + (25.0 - fee_now)
control_repeat = 100 * obs["control_repeat_users"].iloc[0] / obs["control_night_users"].iloc[0]

# per-city utilisation: night orders per store-night and margin per order at Rs 25
stores_by_city = con.execute("""
SELECT city, SUM(CASE WHEN night_enabled THEN 1 ELSE 0 END) AS night_stores
FROM read_parquet('data/clean/stores.parquet') GROUP BY city
""").fetchdf().set_index("city")["night_stores"].to_dict()
obs["night_stores"] = obs["city"].map(stores_by_city)
obs["orders_per_store_night"] = obs["night_orders"] / (obs["night_stores"] * NIGHTS)
obs["var_margin_per_order_25"] = (obs["variable_margin"] / obs["night_orders"]) + (25.0 - fee_now)
obs["breakeven_orders_per_store_night"] = STORE_COST / obs["var_margin_per_order_25"]
obs["margin_per_order_4stores_fee25"] = obs["var_margin_per_order_25"] - STORE_COST / obs["orders_per_store_night"]
obs["margin_per_order_2stores_fee25"] = obs["var_margin_per_order_25"] - STORE_COST / (obs["orders_per_store_night"] * 2)
city_util = obs[["city", "night_orders", "night_stores", "orders_per_store_night",
                 "var_margin_per_order_25", "breakeven_orders_per_store_night",
                 "margin_per_order_4stores_fee25", "margin_per_order_2stores_fee25"]].round(2)
city_util.to_csv(OUT / "city_utilisation.csv", index=False)
print("=== City utilisation (at Rs 25 fee for every night order) ===")
print(city_util.to_string(index=False))

# ------------------------------------------------------------------ scenarios (8-week frame)
# demand under "charge Rs 25 for all" = control behaviour scaled to all 42,000 users
scale = 42000 / 20902
dem25 = obs["control_orders"] * scale          # per-city demand at Rs 25 fee
dem25_total = dem25.sum()

scen = []

def add(name, orders, var_margin_total, fixed_stores, note):
    fixed = fixed_stores * STORE_COST * NIGHTS
    cm = var_margin_total - fixed
    scen.append({"scenario": name, "night_orders_8wk": round(orders), "stores": fixed_stores,
                 "variable_margin_rs": round(var_margin_total), "fixed_store_cost_rs": round(fixed),
                 "contribution_margin_rs": round(cm),
                 "margin_per_order_rs": round(cm / orders, 2) if orders else 0.0, "assumption": note})


add("S0 status quo (free for half, 16 stores)", tot, tot_var, 16,
    "observed since launch: 29,343 night orders, blended fee Rs 11.57, fixed cost Rs 2.06M")
add("S1 charge Rs 25 for all (16 stores)", dem25_total, dem25_total * var_per_order_25, 16,
    "demand = control behaviour (0.650 night orders/user) scaled to all 42,000 users; "
    "variable margin Rs 62.14/order at the Rs 25 fee")
s2_stores = {"Bengaluru": 4, "Mumbai": 4, "Gurugram": 2, "Hyderabad": 2}
s2_store_total = sum(s2_stores.values())
s2_var = (dem25 * obs["var_margin_per_order_25"]).sum()
add("S2 Rs 25 + consolidate GGN/HYD to 2 stores (12 stores)", dem25_total, s2_var, s2_store_total,
    "same demand as S1; Gurugram & Hyderabad run 2 night stores each -> their utilisation "
    "doubles to ~Bengaluru levels, fixed cost drops 25%")
keep = obs["city"].isin(["Bengaluru", "Mumbai"])
s3_orders = dem25[keep].sum()
s3_var = (dem25[keep] * obs.loc[keep, "var_margin_per_order_25"]).sum()
add("S3 exit night in GGN/HYD, keep BLR/BOM at Rs 25 (8 stores)", s3_orders, s3_var, 8,
    "night delivery only in Bengaluru & Mumbai; GGN/HYD lose night service entirely")
add("S4 shut night delivery everywhere", 0, 0.0, 0,
    "night CM goes to zero; the day business is unaffected (day margin +Rs 97.17/order)")

scdf = pd.DataFrame(scen)
scdf.to_csv(OUT / "scenarios.csv", index=False)
print("\n=== Scenarios (8-week horizon, same as the data) ===")
print(scdf.to_string(index=False))

summary = {
    "var_margin_per_order_today": round(var_per_order, 2),
    "blended_fee_today": round(fee_now, 2),
    "var_margin_per_order_at_fee25": round(var_per_order_25, 2),
    "control_repeat_rate_pct": round(control_repeat, 2),
    "demand_at_fee25_8wk": round(dem25_total),
    "breakeven_orders_per_night_16stores": round(16 * STORE_COST / var_per_order_25),
    "current_orders_per_night": round(tot / NIGHTS, 1),
    "forecast_orders_per_night": 480.0,
    "best_scenario": scdf.loc[scdf["contribution_margin_rs"].idxmax(), "scenario"],
    "scenarios": scen,
    "city_utilisation": city_util.to_dict(orient="records"),
}
(OUT / "scenario_summary.json").write_text(json.dumps(summary, indent=2))
print(f"\nControl-group night repeat rate at the Rs 25 fee: {control_repeat:.1f}%")
print("Saved: outputs/scenarios.csv, outputs/city_utilisation.csv, outputs/scenario_summary.json")
