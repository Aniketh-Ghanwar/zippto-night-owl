"""
Zippto Night Owl - dashboard
==============================
Run:   streamlit run dashboard/app.py        (from the repo root)

Tabs:
  Overview    KPIs (orders, GMV, AOV, margin/order, repeat rate, on-time %),
              weekly trend, hour profile, city drill-down
  Economics   margin build-up by band, margin per order by city/hour, store-night utilisation
  Experiment  free delivery vs control: demand, conversion, margin, weekly novelty
  Forecast    night demand history + 4-week forecast + break-even lines
  Ask the data  type a question; a rule-based SQL builder works offline, and a
               GenAI engine (any OpenAI-compatible endpoint) writes the DuckDB SQL
               when an API key is configured - validated SELECT-only, then run locally

Filters (sidebar): city, hour band, week range, experiment group.
Data: data/clean/*.parquet produced by src/01_clean_data.py.
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "outputs"

TEAL = "#248e59"
SLATE = "#a9b1ad"
SLATE_DARK = "#5a6560"
RED = "#944a43"
AMBER = "#967d4b"

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide")

CITY_BANDS = ["Night (00-04)", "Morning (04-12)", "Afternoon (12-18)", "Evening (18-24)"]


# ------------------------------------------------------------------ data loading
@st.cache_data(ttl=600)
def load_data():
    orders = pd.read_parquet(CLEAN / "orders.parquet")
    refunds = pd.read_parquet(CLEAN / "refunds.parquet")
    store_nights = pd.read_parquet(CLEAN / "store_nights.parquet")
    forecast = pd.read_csv(OUT / "night_forecast.csv") if (OUT / "night_forecast.csv").exists() else None
    return orders, refunds, store_nights, forecast


orders, refunds, store_nights, forecast = load_data()
LAUNCH_WEEK = 9

# ------------------------------------------------------------------ sidebar filters
st.sidebar.title("Zippto Night Owl")
st.sidebar.caption("16 weeks, 4 cities. Night = 00:00-04:00 IST. Launch = 28 Sep 2026 (week 9).")

cities_all = sorted(orders["city"].unique())
sel_cities = st.sidebar.multiselect("City", cities_all, default=cities_all)

sel_bands = st.sidebar.multiselect(
    "Hour band", CITY_BANDS, default=CITY_BANDS,
    help="Night = 00:00-04:00 IST. Hours 04-06 have no orders in this dataset.")

w_lo, w_hi = st.sidebar.select_slider(
    "Week range (week 1 = 3 Aug 2026)",
    options=list(range(1, 17)), value=(1, 16))

sel_group = st.sidebar.radio("Experiment group", ["All", "control", "free_delivery"])

st.sidebar.divider()
st.sidebar.markdown(
    "**Def.** Margin per order = net revenue (22% x (GMV - discount) + fee) "
    "minus rider, packaging and the night store cost allocated to the view.")


# ------------------------------------------------------------------ filter helpers
def apply_filters(df, group_filter=True):
    m = df["city"].isin(sel_cities) & df["hour_band"].isin(sel_bands) \
        & df["week_num"].between(w_lo, w_hi) & (df["status"] == "DELIVERED")
    if group_filter and sel_group != "All":
        m &= df["experiment_group"] == sel_group
    return df[m]


d = apply_filters(orders)                       # filtered delivered orders
d_night = d[d["is_night"]]

# store-night cost for the current window (cities + weeks), allocated to the view's
# night orders so that looking at one experiment group alone does not double-count
sn = store_nights[store_nights["city"].isin(sel_cities)]
week_start = pd.Timestamp("2026-08-03") + pd.Timedelta(weeks=w_lo - 1)
week_end = pd.Timestamp("2026-08-03") + pd.Timedelta(weeks=w_hi)
sn_win = sn[(sn["date"] >= week_start) & (sn["date"] < week_end)]
store_cost_total = float(sn_win["night_store_cost"].sum())

night_orders_window_all_groups = int(
    ((orders["city"].isin(sel_cities)) & (orders["week_num"].between(w_lo, w_hi))
     & (orders["status"] == "DELIVERED") & (orders["is_night"])).sum())
store_cost_view = store_cost_total * (len(d_night) / night_orders_window_all_groups
                                      if night_orders_window_all_groups else 0.0)


def kpis(df, store_cost=0.0):
    if len(df) == 0:
        return dict(orders=0, gmv=0, aov=0, margin=0, repeat=np.nan, on_time=np.nan)
    per_cust = df.groupby("customer_id").size()
    return dict(
        orders=len(df),
        gmv=df["gmv"].sum(),
        aov=df["gmv"].mean(),
        margin=(df["net_revenue"].sum() - df["rider_cost"].sum()
                - df["packaging_cost"].sum() - store_cost) / len(df),
        repeat=100 * (per_cust >= 2).sum() / len(per_cust),
        on_time=100 * df["on_time"].mean(),
    )


k = kpis(d, store_cost_view)


def kpi_card(label, value, help_text=None):
    st.metric(label, value, help=help_text)


# ------------------------------------------------------------------ Overview tab
tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["Overview", "Unit economics", "Experiment", "Night forecast", "Ask the data"])

with tab1:
    st.subheader(f"Overview - {' / '.join(sel_cities) if len(sel_cities) < 4 else 'all cities'}")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Delivered orders", f"{k['orders']:,}")
    c2.metric("GMV", f"Rs {k['gmv'] / 1e7:,.2f} Cr")
    c3.metric("AOV", f"Rs {k['aov']:,.0f}")
    c4.metric("Margin / order", f"Rs {k['margin']:,.1f}",
              help="Net revenue - rider - packaging - allocated night store cost")
    c5.metric("Repeat rate", f"{k['repeat']:.1f}%" if pd.notna(k["repeat"]) else "-",
              help="Customers with 2+ orders in the current view / customers with 1+")
    c6.metric("On-time %", f"{k['on_time']:.1f}%" if pd.notna(k["on_time"]) else "-")

    wcol, hcol = st.columns([3, 2])
    with wcol:
        wk = (d.groupby(["week_num", "is_night"]).size().reset_index(name="orders")
              .pivot(index="week_num", columns="is_night", values="orders").fillna(0)
              .rename(columns={True: "night", False: "day"}).reset_index())
        for _c in ["night", "day"]:
            if _c not in wk.columns:
                wk[_c] = 0
        fig = go.Figure()
        fig.add_bar(x=wk["week_num"], y=wk["day"], name="day", marker_color=SLATE)
        fig.add_bar(x=wk["week_num"], y=wk["night"], name="night", marker_color=TEAL)
        fig.add_vline(x=8.5, line_dash="dash", line_color=SLATE_DARK,
                      annotation_text="night launch", annotation_font_size=10)
        fig.update_layout(barmode="stack", height=330, margin=dict(t=30, l=10, r=10, b=10),
                          yaxis_title="orders", xaxis_title="week", xaxis_dtick=1,
                          legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig, width='stretch')
    with hcol:
        hp = d.groupby("hour").size().reset_index(name="orders")
        fig = px.bar(hp, x="hour", y="orders", color="hour",
                     color_discrete_sequence=[TEAL if h < 4 else SLATE for h in hp["hour"]])
        fig.update_layout(height=330, margin=dict(t=30, l=10, r=10, b=10), showlegend=False,
                          xaxis_title="hour of day (IST)", yaxis_title="orders")
        st.plotly_chart(fig, width='stretch')

    # ---- city drill-down
    st.markdown("#### Drill down by city")
    drill_city = st.selectbox("City", ["(all cities)"] + cities_all)
    if drill_city == "(all cities)":
        city_tbl = []
        for city in sel_cities:
            dc = d[d["city"] == city]
            dcn = dc[dc["is_night"]]
            sc = store_cost_total * (len(dcn) / night_orders_window_all_groups
                                     if night_orders_window_all_groups else 0)
            kk = kpis(dc, sc)
            city_tbl.append({"city": city, "orders": kk["orders"],
                             "GMV (Rs Cr)": round(kk["gmv"] / 1e7, 2),
                             "AOV (Rs)": round(kk["aov"]),
                             "margin/order (Rs)": round(kk["margin"], 1),
                             "night orders": len(dcn),
                             "repeat %": round(kk["repeat"], 1) if pd.notna(kk["repeat"]) else None,
                             "on-time %": round(kk["on_time"], 1) if pd.notna(kk["on_time"]) else None})
        st.dataframe(pd.DataFrame(city_tbl).set_index("city"), width='stretch')
    else:
        dc = d[d["city"] == drill_city]
        dcn = dc[dc["is_night"]]
        # this city's share of the window's night orders carries that share of the fixed cost
        share = len(dcn) / night_orders_window_all_groups if night_orders_window_all_groups else 0.0
        sc = store_cost_total * share
        kk = kpis(dc, sc)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("orders", f"{kk['orders']:,}")
        m2.metric("GMV", f"Rs {kk['gmv'] / 1e7:,.2f} Cr")
        m3.metric("margin/order", f"Rs {kk['margin']:,.1f}")
        m4.metric("night orders", f"{len(dcn):,}")
        wkcity = (dc.groupby(["week_num", "is_night"]).size().reset_index(name="orders")
                  .pivot(index="week_num", columns="is_night", values="orders").fillna(0)
                  .rename(columns={True: "night", False: "day"}).reset_index())
        for _c in ["night", "day"]:
            if _c not in wkcity.columns:
                wkcity[_c] = 0
        fig = go.Figure()
        fig.add_bar(x=wkcity["week_num"], y=wkcity["day"], name="day", marker_color=SLATE)
        fig.add_bar(x=wkcity["week_num"], y=wkcity["night"], name="night", marker_color=TEAL)
        fig.update_layout(barmode="stack", height=300, margin=dict(t=30, l=10, r=10, b=10),
                          yaxis_title="orders", xaxis_title="week", xaxis_dtick=1,
                          legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig, width='stretch')
        # store drill-down for night orders
        if len(dcn):
            stores = (dcn.groupby("store_id").agg(orders=("order_id", "count"),
                                                  aov=("gmv", "mean")).reset_index())
            st.markdown("##### Night orders by store (this city)")
            st.dataframe(stores.set_index("store_id").round(0), width='stretch')

# ------------------------------------------------------------------ Economics tab
with tab2:
    st.subheader("Unit economics")
    bands = ["Night (00-04)", "Morning (04-12)", "Afternoon (12-18)", "Evening (18-24)"]
    rows = []
    for band in bands:
        db = d[d["hour_band"] == band]
        if len(db) == 0:
            continue
        dbn = db[db["is_night"]]
        sc = store_cost_total * (len(dbn) / night_orders_window_all_groups
                                 if night_orders_window_all_groups else 0)
        rows.append({
            "hour band": band,
            "orders": len(db),
            "GMV (Rs)": round(db["gmv"].sum()),
            "net revenue (Rs)": round(db["net_revenue"].sum()),
            "rider (Rs)": round(db["rider_cost"].sum()),
            "packaging (Rs)": round(db["packaging_cost"].sum()),
            "night store cost (Rs)": round(sc),
            "contribution margin (Rs)": round(db["net_revenue"].sum() - db["rider_cost"].sum()
                                              - db["packaging_cost"].sum() - sc),
            "margin / order (Rs)": round((db["net_revenue"].sum() - db["rider_cost"].sum()
                                          - db["packaging_cost"].sum() - sc) / len(db), 1),
        })
    st.dataframe(pd.DataFrame(rows).set_index("hour band"), width='stretch')
    st.caption("Net revenue = 22% x (GMV - discount) + delivery fee. The night store cost "
               "(Rs 2,300 x night-enabled stores x nights in the selected window) is allocated "
               "to the night band only - including store-nights with zero orders, as the cost sheet requires.")

    colA, colB = st.columns(2)
    with colA:
        rows = []
        for city in sel_cities:
            for band_flag, band_name in [(False, "day"), (True, "night")]:
                dbn = d[(d["city"] == city) & (d["is_night"] == band_flag)]
                if len(dbn) == 0:
                    continue
                sc = store_cost_total * (len(dbn) / night_orders_window_all_groups
                                         if night_orders_window_all_groups and band_flag else 0)
                rows.append({"city": city, "band": band_name,
                             "margin / order (Rs)": round((dbn["net_revenue"].sum() - dbn["rider_cost"].sum()
                                                           - dbn["packaging_cost"].sum() - sc) / len(dbn), 1)})
        if rows:
            pdf_ = pd.DataFrame(rows)
            fig = px.bar(pdf_, x="city", y="margin / order (Rs)", color="band",
                         color_discrete_map={"night": TEAL, "day": SLATE}, barmode="group")
            fig.add_hline(y=0, line_color=SLATE_DARK)
            fig.update_layout(height=340, margin=dict(t=30, l=10, r=10, b=10),
                              legend=dict(orientation="h", y=1.12))
            st.plotly_chart(fig, width='stretch')
    with colB:
        mh = d.groupby("hour").apply(
            lambda g: (g["net_revenue"].sum() - g["rider_cost"].sum() - g["packaging_cost"].sum()) / len(g),
            include_groups=False).reset_index(name="margin / order (Rs)")
        fig = px.bar(mh, x="hour", y="margin / order (Rs)",
                     color_discrete_sequence=[TEAL if h < 4 else SLATE for h in mh["hour"]])
        fig.add_hline(y=0, line_color=SLATE_DARK)
        fig.update_layout(height=340, margin=dict(t=30, l=10, r=10, b=10),
                          xaxis_title="hour (IST) - variable margin, before the fixed night store cost")
        st.plotly_chart(fig, width='stretch')

    st.markdown("##### Night store utilisation (selected window)")
    if len(sn_win):
        util = (sn_win.groupby("city").agg(store_nights=("store_id", "count"),
                                           orders=("orders", "sum"),
                                           cost=("night_store_cost", "sum")).reset_index())
        util["orders / store-night"] = (util["orders"] / util["store_nights"]).round(1)
        util["cost / order (Rs)"] = (util["cost"] / util["orders"].replace(0, np.nan)).round(1)
        st.dataframe(util.set_index("city"), width='stretch')

# ------------------------------------------------------------------ Experiment tab
with tab3:
    st.subheader("Free night delivery vs control (since launch, week 9+)")
    st.caption("Randomisation checked in the report: city mix, signup cohort and pre-launch "
               "order frequency are balanced (all p > 0.08); the fee waiver reached 100% of "
               "treatment night orders.")
    dl = orders[(orders["since_launch"]) & (orders["status"] == "DELIVERED")
                & (orders["city"].isin(sel_cities)) & (orders["week_num"].between(w_lo, w_hi))]
    exp_users = pd.read_parquet(CLEAN / "experiment.parquet")
    n_t = (exp_users["experiment_group"] == "free_delivery").sum()
    n_c = (exp_users["experiment_group"] == "control").sum()

    def exp_row(grp, label):
        dg = dl[dl["experiment_group"] == grp]
        dgn = dg[dg["is_night"]]
        conv = 100 * dgn["customer_id"].nunique() / (n_t if grp == "free_delivery" else n_c)
        var_margin = dgn["net_revenue"].sum() - dgn["rider_cost"].sum() - dgn["packaging_cost"].sum()
        return {"group": label, "night orders": len(dgn),
                "night orders / user": round(len(dgn) / (n_t if grp == "free_delivery" else n_c), 3),
                "night conversion %": round(conv, 1),
                "night AOV (Rs)": round(dgn["gmv"].mean()) if len(dgn) else None,
                "night var. margin / user (Rs)": round(var_margin / (n_t if grp == "free_delivery" else n_c), 1),
                "day orders / user": round((len(dg) - len(dgn)) / (n_t if grp == "free_delivery" else n_c), 3)}

    st.dataframe(pd.DataFrame([exp_row("control", "control (Rs 25 fee)"),
                               exp_row("free_delivery", "free delivery (Rs 0)")]).set_index("group"),
                 width='stretch')

    wl = pd.read_csv(OUT / "experiment_weekly_lift.csv") if (OUT / "experiment_weekly_lift.csv").exists() else None
    if wl is not None:
        fig = go.Figure()
        fig.add_scatter(x=wl["week_num"], y=wl["control"], name="control", mode="lines+markers",
                        line=dict(color=SLATE_DARK))
        fig.add_scatter(x=wl["week_num"], y=wl["free_delivery"], name="free delivery",
                        mode="lines+markers", line=dict(color=TEAL))
        fig.update_layout(height=300, margin=dict(t=30, l=10, r=10, b=10),
                          xaxis_title="week", xaxis_dtick=1, yaxis_title="night orders / assigned user",
                          legend=dict(orientation="h", y=1.15))
        st.plotly_chart(fig, width='stretch')
        fig2 = go.Figure()
        fig2.add_scatter(x=wl["week_num"], y=wl["lift_pct"], mode="lines+markers",
                         line=dict(color=TEAL), name="lift %")
        fig2.add_scatter(x=wl["week_num"], y=wl["lift_ci_low"], mode="lines",
                         line=dict(color=SLATE, dash="dot"), name="95% CI low")
        fig2.add_scatter(x=wl["week_num"], y=wl["lift_ci_high"], mode="lines",
                         line=dict(color=SLATE, dash="dot"), name="95% CI high")
        fig2.add_hline(y=0, line_color=SLATE_DARK)
        fig2.update_layout(height=300, margin=dict(t=30, l=10, r=10, b=10),
                           xaxis_title="week", xaxis_dtick=1, yaxis_title="treatment lift (%)",
                           legend=dict(orientation="h", y=1.15))
        st.plotly_chart(fig2, width='stretch')
        st.caption("The lift fades from +37% in launch week to ~0% by week 16: a novelty effect, "
                   "not a durable habit change. Cumulative 8-week lift: +14.9% (p < 0.001).")

# ------------------------------------------------------------------ Forecast tab
with tab4:
    st.subheader("Night demand forecast (all cities, current policy)")
    if forecast is not None:
        forecast["date"] = pd.to_datetime(forecast["date"])
        hist = forecast[forecast["kind"] == "actual"]
        fut = forecast[forecast["kind"] == "forecast"]
        fig = go.Figure()
        fig.add_scatter(x=hist["date"], y=hist["value"], name="actual", line=dict(color=SLATE_DARK))
        fig.add_scatter(x=fut["date"], y=fut["forecast"], name="forecast", line=dict(color=TEAL, dash="dash"))
        fig.add_scatter(x=pd.concat([hist["date"].tail(1), fut["date"]]),
                        y=pd.concat([hist["fitted"].tail(1), fut["forecast"]]),
                        line=dict(color=TEAL, dash="dash"), showlegend=False)
        fig.add_scatter(x=fut["date"], y=fut["hi95"], name="95% upper", line=dict(color=SLATE, dash="dot"))
        fig.add_scatter(x=fut["date"], y=fut["lo95"], name="95% lower", line=dict(color=SLATE, dash="dot"))
        fig.add_hline(y=755, line_color=RED, line_dash="dash",
                      annotation_text="break-even, current pricing (755/night)",
                      annotation_font_color=RED, annotation_font_size=10)
        fig.add_hline(y=445, line_color=AMBER, line_dash="dash",
                      annotation_text="break-even, Rs 25 fee + 12 stores (445/night)",
                      annotation_font_color=AMBER, annotation_font_size=10)
        fig.update_layout(height=420, margin=dict(t=30, l=10, r=10, b=10),
                          yaxis_title="night orders", legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig, width='stretch')
        st.caption("Trend + day-of-week OLS on 56 nights; holdout MAPE 4.6%. Forecast ~480/night "
                   "vs 755 needed at today's pricing - volume alone will not close the gap.")

# ------------------------------------------------------------------ Ask the data tab
def build_rule_sql(q: str):
    """Deterministic keyword interpreter -> (sql, understood_label)."""
    q_l = q.lower()
    METRIC_SQL = {
        "orders": ("COUNT(*) AS orders", False),
        "gmv": ("ROUND(SUM(gmv), 2) AS gmv", False),
        "aov": ("ROUND(AVG(gmv), 2) AS aov", False),
        "margin": ("ROUND((SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)) / COUNT(*), 2) AS margin_per_order_before_store_cost", False),
        "on time": ("ROUND(100.0 * AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct", False),
        "on-time": ("ROUND(100.0 * AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct", False),
        "refund rate": ("ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct", True),
        "refunds": ("ROUND(SUM(refund_amount), 2) AS refunded, ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct", True),
        "customers": ("COUNT(DISTINCT customer_id) AS customers", False),
        "repeat": ("ROUND(100.0 * SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct, COUNT(*) AS customers", False),
    }
    metric = next((m for m in METRIC_SQL if m in q_l), "orders")
    by_city = "city" in q_l or "cities" in q_l
    by_week = "week" in q_l
    by_hour = "hour" in q_l and "store" not in q_l
    by_band = ("night vs day" in q_l) or ("band" in q_l) or ("night and day" in q_l)
    by_group = "group" in q_l or "control" in q_l or "free delivery" in q_l or "experiment" in q_l
    night_only = ("night" in q_l and "vs" not in q_l and " and " not in q_l) or " at night" in q_l
    day_only = q_l.strip().startswith("day") or " day orders" in q_l
    since_launch = "since launch" in q_l or "post" in q_l or "week 9" in q_l

    expr, needs_refunds = METRIC_SQL[metric]
    if by_band:
        group_expr, group_name = "CASE WHEN is_night THEN 'night' ELSE 'day' END", "band"
    elif by_city:
        group_expr, group_name = "city", "city"
    elif by_week:
        group_expr, group_name = "week_num", "week"
    elif by_hour:
        group_expr, group_name = "hour", "hour"
    elif by_group:
        group_expr, group_name = "experiment_group", "experiment_group"
    else:
        group_expr, group_name = None, None

    if metric == "repeat":
        base = f"""
WITH per_customer AS (
    SELECT customer_id, COUNT(*) AS n
    FROM read_parquet('{CLEAN}/orders.parquet')
    WHERE status = 'DELIVERED'"""
        conds = []
        if since_launch:
            conds.append("AND since_launch")
        if night_only:
            conds.append("AND is_night")
        if day_only:
            conds.append("AND NOT is_night")
        base += (" " + " ".join(conds) + "\n    GROUP BY customer_id\n)"
                 f"\nSELECT {expr} FROM per_customer")
    elif needs_refunds:
        base = f"""
SELECT {group_expr + ' AS ' + group_name + ', ' if group_expr else ''}{expr}
FROM (
    SELECT o.city, o.week_num, o.hour, o.is_night, o.gmv, o.since_launch, o.experiment_group,
           COALESCE(r.refund_amount, 0) AS refund_amount
    FROM read_parquet('{CLEAN}/orders.parquet') o
    LEFT JOIN read_parquet('{CLEAN}/refunds.parquet') r ON r.orig_order_id = o.order_id
    WHERE o.status = 'DELIVERED'"""
        conds = []
        if since_launch:
            conds.append("AND o.since_launch")
        if night_only:
            conds.append("AND o.is_night")
        if day_only:
            conds.append("AND NOT o.is_night")
        base += (" " + " ".join(conds) + "\n)" + (f"\nGROUP BY {group_expr} ORDER BY {group_expr}" if group_expr else ""))
    else:
        base = f"""
SELECT {group_expr + ' AS ' + group_name + ', ' if group_expr else ''}{expr}
FROM read_parquet('{CLEAN}/orders.parquet')
WHERE status = 'DELIVERED'"""
        conds = []
        if since_launch:
            conds.append("AND since_launch")
        if night_only:
            conds.append("AND is_night")
        if day_only:
            conds.append("AND NOT is_night")
        base += (" " + " ".join(conds) + (f"\nGROUP BY {group_expr} ORDER BY {group_expr}" if group_expr else ""))

    understood = [metric] + (["group by " + group_name] if group_name else []) \
        + (["night only"] if night_only else []) + (["day only"] if day_only else []) \
        + (["since launch"] if since_launch else [])
    return base, ", ".join(understood)


def run_ask_sql(sql: str):
    try:
        return duckdb.connect().execute(sql).fetchdf(), ""
    except Exception as e:  # noqa: BLE001
        return None, str(e)


with tab5:
    st.subheader("Ask the data")
    st.caption("Two engines. The rule-based interpreter works offline; the GenAI engine sends "
               "your question to an LLM which writes the DuckDB SQL - the model only sees the "
               "schema, its SQL is validated (SELECT-only, project files only) and executed "
               "locally. Both always show the SQL they ran.")
    examples = [
        "night orders by city since launch",
        "aov by night vs day since launch",
        "gmv by week",
        "margin per order by city for night orders since launch",
        "on-time % by hour band since launch",
        "orders by hour since launch",
    ]
    q = st.text_input("Your question", value=examples[0])
    st.markdown("Try: " + " · ".join(f"`{e}`" for e in examples))

    engine = st.radio(
        "Engine", ["Rule-based (offline)", "GenAI (LLM-written SQL)"],
        horizontal=True,
        help="GenAI mode needs an API key: set llm_api_key / LLM_API_KEY "
             "(see README). Without a key it falls back to the rule-based engine.",
    )

    rule_sql, rule_label = build_rule_sql(q)

    if engine.startswith("GenAI"):
        import llm_ask

        cfg = llm_ask.llm_settings()
        orders_path = f"{CLEAN}/orders.parquet"
        refunds_path = f"{CLEAN}/refunds.parquet"
        store_nights_path = f"{CLEAN}/store_nights.parquet"
        prompt = llm_ask.system_prompt(orders_path, refunds_path, store_nights_path)
        table_paths = [orders_path, refunds_path, store_nights_path]
        if not cfg["key"]:
            st.info("No API key found (llm_api_key in Streamlit secrets, or LLM_API_KEY env var "
                    "locally). Showing the rule-based result instead - add a key to enable the "
                    "GenAI engine.")
            res, err = run_ask_sql(rule_sql)
            st.markdown(f"**Understood (rule-based):** {rule_label}")
            if res is None:
                st.error(f"Could not build a query for that. Try one of the examples. ({err})")
            else:
                st.dataframe(res, width='stretch', height=min(400, 40 * len(res) + 60))
            st.code(rule_sql, language="sql")
        else:
            raw, err = llm_ask.generate_sql(q, prompt)
            sql, v_err = llm_ask.validate_sql(raw, table_paths) if raw else ("", err)
            if v_err:
                st.warning(f"GenAI engine rejected: {v_err}")
                if raw:
                    with st.expander("What the model returned"):
                        st.code(raw, language="sql")
                st.markdown("**Rule-based fallback:**")
                res, err2 = run_ask_sql(rule_sql)
                st.markdown(f"**Understood (rule-based):** {rule_label}")
                if res is None:
                    st.error(f"Could not build a query for that. Try one of the examples. ({err2})")
                else:
                    st.dataframe(res, width='stretch', height=min(400, 40 * len(res) + 60))
                st.code(rule_sql, language="sql")
            else:
                st.caption(f"SQL generated by {cfg['model']}, validated (single SELECT, "
                           "read-only function allowlist, exact project-file allowlist), "
                           "executed locally in DuckDB with a 20s timeout and a "
                           "500-row result cap.")
                res, err, truncated = llm_ask.execute_safely(sql)
                if res is None:
                    st.error(f"The generated SQL failed: {err}")
                    with st.expander("Generated SQL"):
                        st.code(sql, language="sql")
                else:
                    if truncated:
                        st.caption("Showing the first 500 rows of the result.")
                    st.dataframe(res, width='stretch', height=min(400, 40 * len(res) + 60))
                    st.code(sql, language="sql")
    else:
        st.markdown(f"**Understood:** {rule_label}")
        res, err = run_ask_sql(rule_sql)
        if res is None:
            st.error(f"Could not build a query for that. Try one of the examples. ({err})")
        else:
            st.dataframe(res, width='stretch', height=min(400, 40 * len(res) + 60))
        st.code(rule_sql, language="sql")
