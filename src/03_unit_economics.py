"""
Zippto Night Owl - Step 3: unit economics (M2)
================================================
Run from the repo root:  python src/03_unit_economics.py

Builds the contribution margin build-up (GMV -> net revenue after discounts ->
minus rider, packaging, night store cost) by hour band and city, since launch.
Night store cost is the FULL fixed cost (Rs 2,300 x 16 stores x 56 nights,
incl. zero-order store-nights) spread over night orders.

Outputs:
  outputs/margin_buildup.csv          band-level build-up, since launch
  outputs/margin_by_band_city.csv     band x city, since launch
  outputs/margin_by_hour.csv          hour 0-23, since launch
  outputs/margin_by_group.csv         night margin x experiment group, since launch
  outputs/margin_sensitivity.csv      before-store-cost and refund-adjusted views
  outputs/margin_summary.json         headline numbers for the report
"""
import json
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
con = duckdb.connect()

# ------------------------------------------------------------------ band build-up
buildup = con.execute("""
WITH d AS (
    SELECT is_night, gmv, discount, delivery_fee, net_revenue, rider_cost, packaging_cost
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
sn AS (
    SELECT SUM(night_store_cost) AS night_store_cost_total
    FROM read_parquet('data/clean/store_nights.parquet')
)
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*)                                  AS orders,
       ROUND(SUM(gmv), 2)                        AS gmv,
       ROUND(SUM(discount), 2)                   AS discounts,
       ROUND(SUM(gmv - discount), 2)             AS gmv_net_of_discount,
       ROUND(SUM(net_revenue - delivery_fee), 2) AS goods_profit_22pct,
       ROUND(SUM(delivery_fee), 2)               AS delivery_fee_revenue,
       ROUND(SUM(net_revenue), 2)                AS net_revenue,
       ROUND(SUM(rider_cost), 2)                 AS rider_cost,
       ROUND(SUM(packaging_cost), 2)             AS packaging_cost,
       ROUND(CASE WHEN is_night THEN ANY_VALUE(sn.night_store_cost_total) ELSE 0 END, 2) AS night_store_cost,
       ROUND(SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)
             - CASE WHEN is_night THEN ANY_VALUE(sn.night_store_cost_total) ELSE 0 END, 2) AS contribution_margin,
       ROUND((SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)
             - CASE WHEN is_night THEN ANY_VALUE(sn.night_store_cost_total) ELSE 0 END) / COUNT(*), 2) AS margin_per_order
FROM d CROSS JOIN sn
GROUP BY is_night
ORDER BY is_night DESC
""").fetchdf()
buildup.to_csv(OUT / "margin_buildup.csv", index=False)
print("=== Margin build-up, since launch ===")
print(buildup.to_string(index=False))

# ------------------------------------------------------------------ band x city
band_city = con.execute("""
WITH d AS (
    SELECT city, is_night, hour_band, net_revenue, rider_cost, packaging_cost
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
sn AS (
    SELECT city, SUM(night_store_cost) AS night_store_cost
    FROM read_parquet('data/clean/store_nights.parquet') GROUP BY city
)
SELECT d.city,
       d.hour_band,
       CASE WHEN d.is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*) AS orders,
       ROUND(SUM(d.net_revenue), 2) AS net_revenue,
       ROUND(SUM(d.rider_cost), 2) AS rider_cost,
       ROUND(SUM(d.packaging_cost), 2) AS packaging_cost,
       ROUND(CASE WHEN d.is_night THEN COALESCE(ANY_VALUE(sn.night_store_cost), 0) ELSE 0 END, 2) AS night_store_cost,
       ROUND(SUM(d.net_revenue) - SUM(d.rider_cost) - SUM(d.packaging_cost)
             - CASE WHEN d.is_night THEN COALESCE(ANY_VALUE(sn.night_store_cost), 0) ELSE 0 END, 2) AS contribution_margin,
       ROUND((SUM(d.net_revenue) - SUM(d.rider_cost) - SUM(d.packaging_cost)
             - CASE WHEN d.is_night THEN COALESCE(ANY_VALUE(sn.night_store_cost), 0) ELSE 0 END) / COUNT(*), 2) AS margin_per_order
FROM d LEFT JOIN sn USING (city)
GROUP BY d.city, d.hour_band, d.is_night
ORDER BY d.city, d.hour_band
""").fetchdf()
# guards: the fixed store cost must hit the night band of each city exactly once,
# and never the day bands
store_total_all = con.execute(
    "SELECT SUM(night_store_cost) AS c FROM read_parquet('data/clean/store_nights.parquet')"
).fetchdf()["c"][0]
assert band_city.loc[band_city["band"] == "day", "night_store_cost"].eq(0).all(), "store cost leaked into day bands"
assert abs(band_city.loc[band_city["band"] == "night", "night_store_cost"].sum() - store_total_all) < 0.01, \
    "city store costs do not add up to the full night store cost"
assert band_city.groupby("city")["night_store_cost"].sum().sub(
    band_city[band_city["band"] == "night"].set_index("city")["night_store_cost"]).abs().max() < 0.01, \
    "a city's store cost appears in more than one row"
band_city.to_csv(OUT / "margin_by_band_city.csv", index=False)

# ------------------------------------------------------------------ by hour of day
# Per-hour economics without the store cost in SQL, then the fixed night store
# cost is allocated to night hours in proportion to each hour's share of night
# orders (so the total always adds up to the full Rs 2,300 x 16 x 56).
by_hour = con.execute("""
SELECT hour,
       COUNT(*)                    AS orders,
       ROUND(AVG(gmv), 2)          AS aov,
       ROUND(SUM(net_revenue), 2)  AS net_revenue,
       ROUND(SUM(rider_cost), 2)   AS rider_cost,
       ROUND(SUM(packaging_cost), 2) AS packaging_cost
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY hour
ORDER BY hour
""").fetchdf()

store_total = con.execute(
    "SELECT SUM(night_store_cost) AS c FROM read_parquet('data/clean/store_nights.parquet')"
).fetchdf()["c"][0]
night_orders_total = int(by_hour.loc[by_hour["hour"] < 4, "orders"].sum())
by_hour["night_store_cost"] = [
    round(store_total * o / night_orders_total, 2) if h < 4 else 0.0
    for h, o in zip(by_hour["hour"], by_hour["orders"])
]
by_hour["contribution_margin"] = (
    by_hour["net_revenue"] - by_hour["rider_cost"] - by_hour["packaging_cost"] - by_hour["night_store_cost"]
).round(2)
by_hour["margin_per_order"] = (by_hour["contribution_margin"] / by_hour["orders"]).round(2)
by_hour.to_csv(OUT / "margin_by_hour.csv", index=False)

# ------------------------------------------------------------------ night margin x experiment group
# The fixed store cost is ONE pool; each group's orders carry their proportional
# share (by count of night orders), so the two rows add up to the full Rs 2.06M.
by_group = con.execute("""
WITH d AS (
    SELECT experiment_group, net_revenue, rider_cost, packaging_cost, gmv, discount, delivery_fee
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
),
sn AS (SELECT SUM(night_store_cost) AS c FROM read_parquet('data/clean/store_nights.parquet')),
agg AS (
    SELECT experiment_group,
           COUNT(*) AS night_orders,
           AVG(gmv) AS night_aov,
           AVG(discount) AS avg_discount,
           AVG(delivery_fee) AS avg_fee_collected,
           SUM(net_revenue) AS net_revenue,
           SUM(rider_cost) AS rider_cost,
           SUM(packaging_cost) AS packaging_cost,
           ANY_VALUE(sn.c) AS store_cost_total
    FROM d CROSS JOIN sn
    GROUP BY experiment_group
)
SELECT experiment_group AS grp,
       night_orders,
       ROUND(night_aov, 2) AS night_aov,
       ROUND(avg_discount, 2) AS avg_discount,
       ROUND(avg_fee_collected, 2) AS avg_fee_collected,
       ROUND(net_revenue, 2) AS net_revenue,
       ROUND(rider_cost, 2) AS rider_cost,
       ROUND(packaging_cost, 2) AS packaging_cost,
       ROUND(store_cost_total * night_orders / SUM(night_orders) OVER (), 2) AS night_store_cost_share,
       ROUND(net_revenue - rider_cost - packaging_cost
             - store_cost_total * night_orders / SUM(night_orders) OVER (), 2) AS contribution_margin,
       ROUND((net_revenue - rider_cost - packaging_cost
             - store_cost_total * night_orders / SUM(night_orders) OVER ()) / night_orders, 2) AS margin_per_order
FROM agg
ORDER BY experiment_group
""").fetchdf()
by_group.to_csv(OUT / "margin_by_group.csv", index=False)
print("\n=== Night margin by experiment group (same fixed store cost allocated by order share) ===")
print(by_group.to_string(index=False))

# ------------------------------------------------------------------ sensitivity views
extra = con.execute("""
WITH d AS (
    SELECT is_night, net_revenue, rider_cost, packaging_cost
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
r AS (
    SELECT order_is_night AS is_night, SUM(refund_amount) AS refunded
    FROM read_parquet('data/clean/refunds.parquet')
    WHERE order_since_launch GROUP BY order_is_night
),
sn AS (SELECT SUM(night_store_cost) AS c FROM read_parquet('data/clean/store_nights.parquet'))
SELECT CASE WHEN d.is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*) AS orders,
       ROUND((SUM(d.net_revenue) - SUM(d.rider_cost) - SUM(d.packaging_cost)) / COUNT(*), 2)
           AS margin_per_order_before_store_cost,
       ROUND((SUM(d.net_revenue) - SUM(d.rider_cost) - SUM(d.packaging_cost)
              - CASE WHEN d.is_night THEN ANY_VALUE(sn.c) ELSE 0 END) / COUNT(*), 2)
           AS margin_per_order_after_store_cost,
       ROUND((SUM(d.net_revenue) - SUM(d.rider_cost) - SUM(d.packaging_cost)
              - CASE WHEN d.is_night THEN ANY_VALUE(sn.c) ELSE 0 END
              - COALESCE(ANY_VALUE(r.refunded), 0)) / COUNT(*), 2)
           AS margin_per_order_refund_adjusted
FROM d LEFT JOIN r USING (is_night) CROSS JOIN sn
GROUP BY d.is_night, r.refunded
ORDER BY d.is_night DESC
""").fetchdf()
extra.to_csv(OUT / "margin_sensitivity.csv", index=False)
print("\n=== Sensitivity: before store cost / after store cost / refund-adjusted ===")
print(extra.to_string(index=False))

# ------------------------------------------------------------------ summary json
n = buildup[buildup["band"] == "night"].iloc[0]
dd = buildup[buildup["band"] == "day"].iloc[0]
worst_city = band_city[band_city["band"] == "night"].sort_values("margin_per_order").iloc[0]
summary = {
    "night": {
        "orders": int(n["orders"]), "gmv": float(n["gmv"]), "discounts": float(n["discounts"]),
        "goods_profit": float(n["goods_profit_22pct"]), "fee_revenue": float(n["delivery_fee_revenue"]),
        "net_revenue": float(n["net_revenue"]), "rider": float(n["rider_cost"]),
        "packaging": float(n["packaging_cost"]), "store_cost": float(n["night_store_cost"]),
        "contribution_margin": float(n["contribution_margin"]),
        "margin_per_order": float(n["margin_per_order"]),
        "aov": round(float(n["gmv"]) / int(n["orders"]), 2),
    },
    "day": {
        "orders": int(dd["orders"]), "gmv": float(dd["gmv"]), "discounts": float(dd["discounts"]),
        "goods_profit": float(dd["goods_profit_22pct"]), "fee_revenue": float(dd["delivery_fee_revenue"]),
        "net_revenue": float(dd["net_revenue"]), "rider": float(dd["rider_cost"]),
        "packaging": float(dd["packaging_cost"]), "store_cost": 0.0,
        "contribution_margin": float(dd["contribution_margin"]),
        "margin_per_order": float(dd["margin_per_order"]),
        "aov": round(float(dd["gmv"]) / int(dd["orders"]), 2),
    },
    "worst_night_city": {"city": str(worst_city["city"]), "margin_per_order": float(worst_city["margin_per_order"])},
    "night_store_cost_per_order": round(float(n["night_store_cost"]) / int(n["orders"]), 2),
    "night_store_cost_total": float(n["night_store_cost"]),
}
(OUT / "margin_summary.json").write_text(json.dumps(summary, indent=2))
print("\nNight store cost per night order: Rs", summary["night_store_cost_per_order"])
print("Saved margin tables to outputs/")
