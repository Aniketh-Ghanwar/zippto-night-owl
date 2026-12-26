"""
Zippto Night Owl - Step 7: charts for the report
==================================================
Run from the repo root:  python src/07_make_charts.py

Fresh-grocery style: white background, one teal accent, muted slate for
comparisons, everything flat and simple. PNGs land in outputs/charts/.
"""
from pathlib import Path

import duckdb
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.use("Agg")

# ---- fonts (Noto Sans SC covers Latin nicely too; DejaVu as fallback)
for f in ["/usr/share/fonts/truetype/chinese/NotoSansSC-Regular.ttf",
          "/usr/share/fonts/truetype/chinese/NotoSansSC-Bold.ttf"]:
    try:
        matplotlib.font_manager.fontManager.addfont(f)
    except Exception:
        pass
plt.rcParams.update({
    "font.sans-serif": ["Noto Sans SC", "DejaVu Sans"],
    "font.family": "sans-serif",
    "axes.unicode_minus": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.edgecolor": "#CBD5E1",
    "axes.grid": True,
    "grid.color": "#E2E8F0",
    "grid.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "font.size": 11,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.titlecolor": "#0F172A",
    "axes.labelcolor": "#334155",
    "xtick.color": "#334155",
    "ytick.color": "#334155",
})

NIGHT = "#248e59"      # cascade ACCENT - the night / treatment colour
DAY = "#a9b1ad"        # neutral - the day / control colour
DAY_DARK = "#5a6560"
NEG = "#944a43"        # semantic error - losses
POS = "#248e59"
AMBER = "#967d4b"      # semantic warning - break-even lines

ROOT = Path(__file__).resolve().parents[1]
CH = ROOT / "outputs" / "charts"
CH.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()


def save(fig, name):
    fig.savefig(CH / name, dpi=220)
    plt.close(fig)
    print("saved", name)


# ================================================================ 1. weekly orders
wk = con.execute("""
SELECT week_num,
       SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
       SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED'
GROUP BY week_num ORDER BY week_num
""").fetchdf()
fig, ax = plt.subplots(figsize=(8.6, 4.4), constrained_layout=True)
x = wk["week_num"]
ax.bar(x, wk["day_orders"], width=0.72, color=DAY, label="day orders")
ax.bar(x, wk["night_orders"], width=0.72, bottom=wk["day_orders"], color=NIGHT, label="night orders")
ax.axvline(8.5, color=DAY_DARK, lw=1.2, ls="--")
ax.text(8.5, ax.get_ylim()[1] * 0.97, " night launch (28 Sep)", va="top", ha="left",
        fontsize=10, color=DAY_DARK)
for i, n in zip(x, wk["night_orders"]):
    if n > 0:
        ax.text(i, wk.loc[wk.week_num == i, "day_orders"].iloc[0] + n + 350, f"{n // 1000}k",
                ha="center", fontsize=9, color=NIGHT)
ax.set_xlabel("week (Mon-Sun; week 1 = 3 Aug 2026)")
ax.set_ylabel("delivered orders")
ax.set_title("Weekly delivered orders: day business flat, night adds ~3.6k/week after launch")
ax.set_xticks(range(1, 17))
ax.legend(loc="upper left", frameon=False)
save(fig, "weekly_orders.png")

# ================================================================ 2. hour profile
hr = con.execute("""
SELECT hour, since_launch, COUNT(*) AS orders
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED'
GROUP BY 1, 2 ORDER BY 1
""").fetchdf()
n_weeks_pre, n_weeks_post = 8, 8
pre = hr[~hr["since_launch"]].groupby("hour")["orders"].sum() / n_weeks_pre / 7
post = hr[hr["since_launch"]].groupby("hour")["orders"].sum() / n_weeks_post / 7
fig, ax = plt.subplots(figsize=(8.6, 4.2), constrained_layout=True)
ax.plot(pre.index, pre.values, color=DAY, lw=2, marker="o", ms=4, label="avg/night, weeks 1-8 (pre-launch)")
ax.plot(post.index, post.reindex(pre.index.union(post.index)).values, color=NIGHT, lw=2,
        marker="o", ms=4, label="avg/day, weeks 9-16 (since launch)")
ax.axvspan(-0.5, 3.5, color=NIGHT, alpha=0.08)
ax.text(1.5, ax.get_ylim()[1] * 0.55, "night window\n00:00-04:00 IST", ha="center",
        fontsize=10, color=NIGHT)
ax.set_xlabel("hour of day (IST)")
ax.set_ylabel("delivered orders per hour")
ax.set_title("Demand by hour: the night window is new demand, 04:00-06:00 stays empty")
ax.set_xticks(range(0, 24, 2))
ax.legend(frameon=False, loc="upper left")
save(fig, "hour_profile.png")

# ================================================================ 3. margin waterfall per order
bu = pd.read_csv(ROOT / "outputs" / "margin_buildup.csv")
fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.2), constrained_layout=True, sharey=True)
for ax, band in zip(axes, ["night", "day"]):
    r = bu[bu["band"] == band].iloc[0]
    n = int(r["orders"])
    steps = [
        ("goods\nprofit 22%", r["goods_profit_22pct"] / n),
        ("delivery\nfee", r["delivery_fee_revenue"] / n),
        ("rider\ncost", -r["rider_cost"] / n),
        ("packaging", -r["packaging_cost"] / n),
    ]
    if band == "night":
        steps.append(("night store\ncost (fixed)", -r["night_store_cost"] / n))
    labels = [s[0] for s in steps] + ["contribution\nmargin / order"]
    cum = 0
    vals = [s[1] for s in steps]
    for i, v in enumerate(vals):
        color = POS if v >= 0 else NEG
        ax.bar(i, v, bottom=cum, color=color, width=0.62)
        ax.text(i, cum + v + (3 if v >= 0 else -8), f"{v:+.0f}", ha="center", fontsize=9.5, color=color)
        cum += v
    ax.bar(len(vals), cum, color=POS if cum >= 0 else NEG, width=0.62)
    ax.text(len(vals), cum + (3 if cum >= 0 else -10), f"{cum:+.0f}", ha="center",
            fontsize=11, fontweight="bold", color=POS if cum >= 0 else NEG)
    ax.axhline(0, color="#475569", lw=1)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=8.6)
    ax.set_title(f"{band} orders (n = {n:,})")
    ax.set_ylim(-110, 130)
axes[0].set_ylabel("Rs per order")
fig.suptitle("Margin build-up per order: night loses Rs 21.52, day earns Rs 97.17", fontweight="bold")
save(fig, "margin_waterfall.png")

# ================================================================ 4. margin by city and band
bc = pd.read_csv(ROOT / "outputs" / "margin_by_band_city.csv")
night = bc[bc["band"] == "night"].set_index("city")
# day margin per city = order-weighted pool of the three day bands
# (total day CM / total day orders), NOT the unweighted mean of band margins
dayb = bc[bc["band"] == "day"]
day_city = (dayb.groupby("city")
            .apply(lambda g: g["contribution_margin"].sum() / g["orders"].sum(),
                   include_groups=False)
            .rename("margin_per_order"))
cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
fig, ax = plt.subplots(figsize=(8.6, 4.2), constrained_layout=True)
x = np.arange(len(cities))
ax.bar(x - 0.19, day_city[cities], width=0.36, color=DAY, label="day (all day bands pooled, order-weighted)")
ax.bar(x + 0.19, night.loc[cities, "margin_per_order"], width=0.36, color=NIGHT, label="night (after fixed store cost)")
for i, city in enumerate(cities):
    v = night.loc[city, "margin_per_order"]
    ax.text(i + 0.19, v - 6, f"{v:+.0f}", ha="center", fontsize=10, color="white", fontweight="bold")
    d = day_city[city]
    ax.text(i - 0.19, d + 2.5, f"{d:+.0f}", ha="center", fontsize=10, color=DAY_DARK)
ax.axhline(0, color="#475569", lw=1)
ax.set_xticks(x)
ax.set_xticklabels(cities)
ax.set_ylabel("contribution margin per order (Rs)")
ax.set_title("Night margins are negative in all cities; losses are largest in Gurugram and Hyderabad",
             fontsize=11.5, loc="left", pad=10)
handles, labels = ax.get_legend_handles_labels()
fig.legend(handles, labels, loc="outside lower center", ncol=2, frameon=False)
save(fig, "margin_city.png")

# ================================================================ 5. experiment weekly lift
wl = pd.read_csv(ROOT / "outputs" / "experiment_weekly_lift.csv")
fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.2), constrained_layout=True)
axes[0].plot(wl["week_num"], wl["control"], color=DAY_DARK, lw=2, marker="o", label="control (Rs 25 fee)")
axes[0].plot(wl["week_num"], wl["free_delivery"], color=NIGHT, lw=2, marker="o", label="free delivery")
axes[0].set_xlabel("week")
axes[0].set_ylabel("night orders per assigned user")
axes[0].set_title("Weekly night demand per user")
axes[0].legend(frameon=False)
axes[0].set_xticks(wl["week_num"])
ax = axes[1]
ax.errorbar(wl["week_num"], wl["lift_pct"],
            yerr=[wl["lift_pct"] - wl["lift_ci_low"], wl["lift_ci_high"] - wl["lift_pct"]],
            color=NIGHT, lw=2, marker="o", capsize=3, ecolor="#94A3B8")
ax.axhline(0, color="#475569", lw=1)
ax.set_xlabel("week")
ax.set_ylabel("lift in night orders per user (%)")
ax.set_title("Treatment lift fades from +37% to ~0%: a novelty effect")
ax.set_xticks(wl["week_num"])
fig.suptitle("Free night delivery: the lift is real but temporary", fontweight="bold")
save(fig, "experiment_weekly.png")

# ================================================================ 6. forecast
fc = pd.read_csv(ROOT / "outputs" / "night_forecast.csv")
fc["date"] = pd.to_datetime(fc["date"])
hist = fc[fc["kind"] == "actual"]
fut = fc[fc["kind"] == "forecast"]
fig, ax = plt.subplots(figsize=(9.4, 4.4), constrained_layout=True)
ax.plot(hist["date"], hist["value"], color=DAY_DARK, lw=1.6, label="actual night orders")
ax.plot(hist["date"], hist["fitted"], color=NIGHT, lw=1.2, ls=":", label="model fit (trend + day-of-week)")
ax.plot(fut["date"], fut["forecast"], color=NIGHT, lw=2, ls="--", label="4-week forecast")
ax.fill_between(fut["date"], fut["lo95"], fut["hi95"], color=NIGHT, alpha=0.12, label="95% interval")
ax.axhline(755, color=NEG, lw=1.2, ls="--")
ax.text(hist["date"].iloc[2], 765, "break-even at current pricing (755/night, 16 stores)", fontsize=9, color=NEG)
ax.axhline(445, color=AMBER, lw=1.2, ls="--")
ax.text(hist["date"].iloc[2], 455, "break-even with Rs 25 fee + 12 stores (445/night)", fontsize=9, color=AMBER)
ax.set_xlabel("date")
ax.set_ylabel("night orders per night")
ax.set_title("Night demand forecast: ~480/night, drifting down - far from the 755 break-even")
ax.legend(frameon=False, loc="upper right", fontsize=9)
ax.set_ylim(300, 850)
save(fig, "forecast.png")

# ================================================================ 7. quality + AOV/on-time panel
q4 = pd.read_csv(ROOT / "outputs" / "question_results" / "q04.csv")
q5 = pd.read_csv(ROOT / "outputs" / "question_results" / "q05.csv")
q9 = pd.read_csv(ROOT / "outputs" / "question_results" / "q09.csv")
fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.8), constrained_layout=True)
ax = axes[0]
ax.bar(["night", "day"], q4.set_index("band").loc[["night", "day"], "aov_gmv"],
       color=[NIGHT, DAY], width=0.55)
for i, v in enumerate(q4.set_index("band").loc[["night", "day"], "aov_gmv"]):
    ax.text(i, v + 8, f"Rs {v:,.0f}", ha="center", fontsize=10)
ax.set_ylim(0, 660)
ax.set_title("AOV (GMV)")
ax.set_ylabel("Rs per order")
ax = axes[1]
ax.bar(["night", "day"], q5.set_index("band").loc[["night", "day"], "on_time_pct"],
       color=[NIGHT, DAY], width=0.55)
for i, v in enumerate(q5.set_index("band").loc[["night", "day"], "on_time_pct"]):
    ax.text(i, v + 1.5, f"{v:.1f}%", ha="center", fontsize=10)
ax.set_ylim(0, 92)
ax.set_title("on-time %")
ax = axes[2]
ax.bar(["night", "day"], q9.set_index("band").loc[["night", "day"], "refund_rate_pct"],
       color=[NIGHT, DAY], width=0.55)
for i, v in enumerate(q9.set_index("band").loc[["night", "day"], "refund_rate_pct"]):
    ax.text(i, v + 0.06, f"{v:.2f}%", ha="center", fontsize=10)
ax.set_ylim(0, 3.4)
ax.set_title("refund rate (% of GMV)")
fig.suptitle("Night baskets are smaller, delivery is more reliable, refunds are higher", fontweight="bold")
save(fig, "night_vs_day_panel.png")

# ================================================================ 8. scenarios
sc = pd.read_csv(ROOT / "outputs" / "scenarios.csv")
fig, ax = plt.subplots(figsize=(9.4, 4.2), constrained_layout=True)
names = ["S0 status quo\n(free for half)", "S1 charge Rs 25\n(16 stores)",
         "S2 Rs 25 + consolidate\nGGN/HYD (12 stores)", "S3 exit GGN/HYD\n(BLR/BOM only)",
         "S4 shut night\n(8 weeks)"]
vals = sc["contribution_margin_rs"] / 100000
colors = [NEG if v < 0 else POS for v in vals]
ax.bar(names, vals, color=colors, width=0.6)
for i, v in enumerate(vals):
    ax.text(i, v + (0.03 if v >= 0 else -0.07), f"{v:+.1f}L", ha="center", fontsize=10.5,
            fontweight="bold", color=colors[i])
ax.axhline(0, color="#475569", lw=1)
ax.set_ylabel("8-week night contribution margin (Rs lakh)")
ax.set_title("Options for the night business: consolidation + Rs 25 fee turns it positive")
ax.tick_params(axis="x", labelsize=8.8)
save(fig, "scenarios.png")

print("All charts saved to outputs/charts/")
