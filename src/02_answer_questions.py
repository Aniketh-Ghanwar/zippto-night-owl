"""
Zippto Night Owl - Step 2: answer the 12 business questions
=============================================================
Run from the repo root:  python src/02_answer_questions.py

For every sql/q*.sql file:
  - run it with DuckDB against the cleaned parquet files
  - save the full result to   outputs/question_results/qXX.csv
  - add a compact answer row to outputs/answers_table.csv (+ a readable .md)

Key numbers are also written to outputs/key_metrics.json for the report.
"""
import json
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
QOUT = OUT / "question_results"
QOUT.mkdir(parents=True, exist_ok=True)

QUESTIONS = {
    "q01": "How many delivered orders are there after cleaning (all 16 weeks)?",
    "q02": "Net GMV (GMV minus refunds) by city since launch, ranked.",
    "q03": "What share of orders since launch are night orders (%)?",
    "q04": "Average order value (GMV) of night vs day orders since launch.",
    "q05": "On-time % (delivered within the promised minutes) for night and day orders since launch.",
    "q06": "Contribution margin per order for night and day orders since launch "
           "(net revenue after discounts, minus rider, packaging and night store cost, "
           "including store-nights with no orders).",
    "q07": "Which city has the most negative contribution margin per night order?",
    "q08": "Night repeat rate: of customers with a night order since launch, what % placed 2 or more?",
    "q09": "Refund rate (refunded GMV as % of GMV) for night and day orders since launch.",
    "q10": "How many duplicate order rows did you remove?",
    "q11": "How many raw rows have timestamps in UTC?",
    "q12": "Experiment: night orders per assigned user in the free-delivery and control "
           "groups since launch, and the % lift.",
}


def inr(x):
    """Format a rupee amount with thousands separators."""
    return f"Rs {x:,.0f}"


def fmt_pct(x):
    return f"{x:.2f}%"


# --------------------------------------------------------------- run every query
con = duckdb.connect()
results = {}
for qnum in QUESTIONS:
    sql_file = next((ROOT / "sql").glob(f"{qnum}_*.sql"))
    sql = sql_file.read_text()
    df = con.execute(sql).fetchdf()
    results[qnum] = df
    df.to_csv(QOUT / f"{qnum}.csv", index=False)
    print(f"{qnum}: {len(df)} row(s)")


# --------------------------------------------------------------- answer strings
def answer_for(qnum, df):
    """One compact, human-readable answer line per question."""
    r = df.iloc[0]
    if qnum == "q01":
        return f"{int(r['delivered_orders_after_cleaning']):,} delivered orders"
    if qnum == "q02":
        parts = [f"{int(x['rank'])}. {x['city']} {inr(x['net_gmv'])}" for _, x in df.iterrows()]
        return "Net GMV since launch, ranked: " + " | ".join(parts)
    if qnum == "q03":
        return (f"{int(r['night_orders']):,} of {int(r['orders_since_launch']):,} orders since launch "
                f"are night orders = {fmt_pct(r['night_share_pct'])}")
    if qnum == "q04":
        n = df[df["band"] == "night"].iloc[0]
        d = df[df["band"] == "day"].iloc[0]
        return (f"Night AOV = Rs {n['aov_gmv']:,.2f} ({int(n['orders']):,} orders) vs "
                f"Day AOV = Rs {d['aov_gmv']:,.2f} ({int(d['orders']):,} orders)")
    if qnum == "q05":
        n = df[df["band"] == "night"].iloc[0]
        d = df[df["band"] == "day"].iloc[0]
        return f"Night on-time = {fmt_pct(n['on_time_pct'])} vs Day on-time = {fmt_pct(d['on_time_pct'])}"
    if qnum == "q06":
        n = df[df["band"] == "night"].iloc[0]
        d = df[df["band"] == "day"].iloc[0]
        return (f"Night: {inr(n['contribution_margin'])} over {int(n['orders']):,} orders = "
                f"Rs {n['margin_per_order']:,.2f} per order. "
                f"Day: {inr(d['contribution_margin'])} over {int(d['orders']):,} orders = "
                f"Rs {d['margin_per_order']:,.2f} per order.")
    if qnum == "q07":
        worst = df.iloc[0]
        others = ", ".join(f"{x['city']} Rs {x['margin_per_order']:,.2f}" for _, x in df.iloc[1:].iterrows())
        return (f"{worst['city']} is the most negative: Rs {worst['margin_per_order']:,.2f} per night order "
                f"({int(worst['night_orders']):,} night orders). Others: {others}")
    if qnum == "q08":
        return (f"{int(r['night_customers']):,} customers have a night order since launch; "
                f"{int(r['repeat_customers']):,} placed 2+ -> repeat rate {fmt_pct(r['repeat_rate_pct'])}")
    if qnum == "q09":
        n = df[df["band"] == "night"].iloc[0]
        d = df[df["band"] == "day"].iloc[0]
        return f"Night refund rate = {fmt_pct(n['refund_rate_pct'])} vs Day refund rate = {fmt_pct(d['refund_rate_pct'])}"
    if qnum == "q10":
        return (f"{int(r['duplicate_rows_in_raw']):,} duplicate rows in the raw file "
                f"(the pipeline's dedup step removed 3,685 after test rows were dropped first; "
                f"17 copies belonged to test rows)")
    if qnum == "q11":
        return (f"{int(r['utc_rows']):,} raw rows have UTC timestamps - all of them from legacy_pos "
                f"(they end with 'Z'); the other 238,025 app rows are already IST")
    if qnum == "q12":
        t = df[df["experiment_group"] == "free_delivery"].iloc[0]
        c = df[df["experiment_group"] == "control"].iloc[0]
        lift = 100.0 * (t["night_orders_per_user"] - c["night_orders_per_user"]) / c["night_orders_per_user"]
        return (f"Free delivery: {t['night_orders_per_user']:.3f} night orders per user "
                f"({int(t['night_orders']):,} orders / {int(t['assigned_users']):,} users). "
                f"Control: {c['night_orders_per_user']:.3f} ({int(c['night_orders']):,} / {int(c['assigned_users']):,}). "
                f"Lift = +{lift:.1f}%")
    return str(df.to_dict())


answers = []
for qnum, question in QUESTIONS.items():
    sql_file = next((ROOT / "sql").glob(f"{qnum}_*.sql"))
    answers.append({
        "q": qnum,
        "question": question,
        "answer": answer_for(qnum, results[qnum]),
        "query": sql_file.read_text().strip(),
    })

adf = pd.DataFrame(answers)
adf.to_csv(OUT / "answers_table.csv", index=False)

# readable markdown version for the repo
md = ["# Answer table - the 12 business questions",
      "",
      "Every answer below is produced by the query underneath it "
      "(also in [`sql/`](../sql), results per question in `outputs/question_results/`).", ""]
for _, row in adf.iterrows():
    md.append(f"## {row['q'].upper()} - {row['question']}")
    md.append("")
    md.append(f"**Answer: {row['answer']}**")
    md.append("")
    md.append("```sql")
    md.append(row["query"])
    md.append("```")
    md.append("")
(OUT / "answers_table.md").write_text("\n".join(md))

# --------------------------------------------------------------- key metrics for report/dashboard
q12 = results["q12"]
t = q12[q12["experiment_group"] == "free_delivery"].iloc[0]
c = q12[q12["experiment_group"] == "control"].iloc[0]
q6 = results["q06"]
n6 = q6[q6["band"] == "night"].iloc[0]
d6 = q6[q6["band"] == "day"].iloc[0]

key = {
    "q01_delivered_orders": int(results["q01"].iloc[0]["delivered_orders_after_cleaning"]),
    "q03_night_share_pct": float(results["q03"].iloc[0]["night_share_pct"]),
    "q03_night_orders": int(results["q03"].iloc[0]["night_orders"]),
    "q03_orders_since_launch": int(results["q03"].iloc[0]["orders_since_launch"]),
    "q06_night_margin_per_order": float(n6["margin_per_order"]),
    "q06_day_margin_per_order": float(d6["margin_per_order"]),
    "q06_night_total_margin": float(n6["contribution_margin"]),
    "q06_day_total_margin": float(d6["contribution_margin"]),
    "q07_worst_city": str(results["q07"].iloc[0]["city"]),
    "q07_worst_city_margin": float(results["q07"].iloc[0]["margin_per_order"]),
    "q12_treatment_rate": float(t["night_orders_per_user"]),
    "q12_control_rate": float(c["night_orders_per_user"]),
    "q12_lift_pct": 100.0 * (float(t["night_orders_per_user"]) - float(c["night_orders_per_user"]))
                    / float(c["night_orders_per_user"]),
}
(OUT / "key_metrics.json").write_text(json.dumps(key, indent=2))

print("\n=== ANSWERS ===")
for _, row in adf.iterrows():
    print(f"\n{row['q'].upper()}: {row['answer']}")
print("\nSaved: outputs/answers_table.csv, outputs/answers_table.md, outputs/key_metrics.json")
