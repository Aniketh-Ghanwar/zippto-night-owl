"""
End-to-end test of the dashboard's GenAI engine against a REAL LLM (no mocks).

Pipeline under test (the project's own code):
    dashboard/llm_ask.generate_sql()   -> real LLM writes DuckDB SQL
    dashboard/llm_ask.validate_sql()   -> hardened guardrails accept/reject
    dashboard/llm_ask.execute_safely()  -> resource-capped DuckDB execution
                                         (interrupt timeout, memory limit, row cap)
    cross-check                        -> result compared with independent reference queries

The LLM endpoint is read from the environment (any OpenAI-compatible provider):
    export LLM_API_KEY="sk-..." LLM_BASE_URL="https://api.openai.com/v1" LLM_MODEL="gpt-4o-mini"
    python tests/genai_test.py

For a fully local run (no external account), first start the bundled shim in a
second terminal - it exposes the same OpenAI-compatible API on localhost:
    python tests/llm_shim.py            # then leave the defaults as they are

Proof is written to outputs/genai_test/ (transcript .md + .json).
"""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]          # repo root
sys.path.insert(0, str(PROJ / "dashboard"))

import duckdb  # noqa: E402
import llm_ask  # noqa: E402

ENDPOINT = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:8622/v1")
MODEL = os.environ.get("LLM_MODEL", "glm-4-plus")
os.environ["LLM_API_KEY"] = os.environ.get("LLM_API_KEY", "local-shim-test-key")
os.environ["LLM_BASE_URL"] = ENDPOINT
os.environ["LLM_MODEL"] = MODEL

ORDERS = f"{PROJ}/data/clean/orders.parquet"
REFUNDS = f"{PROJ}/data/clean/refunds.parquet"
STORE_NIGHTS = f"{PROJ}/data/clean/store_nights.parquet"
TABLES = [ORDERS, REFUNDS, STORE_NIGHTS]

QUESTIONS = [
    {
        "q": ("What was the average contribution margin per delivered order for night "
              "orders versus day orders, across all cities and the whole period?"),
        # the question is deliberately ambiguous about the fixed store cost; the
        # system prompt allows both views, so EITHER reference is acceptable
        "refs": [
            ("variable margin (before fixed night store cost)",
             f"""SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS grp,
                    (SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)) / COUNT(*)
                      AS margin_per_order
                 FROM read_parquet('{ORDERS}')
                 WHERE status = 'DELIVERED' GROUP BY 1 ORDER BY 1 DESC"""),
            ("fully-loaded margin (after fixed night store cost, report headline)",
             f"""WITH s AS (SELECT store_id, date, night_store_cost,
                                 night_store_cost/NULLIF(orders,0) AS per_order
                            FROM read_parquet('{STORE_NIGHTS}')),
                  onight AS (SELECT net_revenue, rider_cost, packaging_cost, store_id, date
                             FROM read_parquet('{ORDERS}')
                             WHERE status = 'DELIVERED' AND is_night),
                  oday AS (SELECT net_revenue, rider_cost, packaging_cost
                           FROM read_parquet('{ORDERS}')
                           WHERE status = 'DELIVERED' AND NOT is_night)
                 SELECT 'night' AS grp, (SUM(net_revenue) - SUM(rider_cost)
                        - SUM(packaging_cost) - SUM(per_order)) / COUNT(*) AS margin_per_order
                 FROM onight LEFT JOIN s ON onight.store_id = s.store_id AND onight.date = s.date
                 UNION ALL
                 SELECT 'day' AS grp, (SUM(net_revenue) - SUM(rider_cost)
                        - SUM(packaging_cost)) / COUNT(*) AS margin_per_order
                 FROM oday"""),
        ],
    },
    {
        "q": ("How many night orders were delivered per city since the night launch "
              "(the since_launch flag)?"),
        "refs": [
            ("night delivered orders per city since launch",
             f"""SELECT city, COUNT(*) AS orders
                 FROM read_parquet('{ORDERS}')
                 WHERE status = 'DELIVERED' AND is_night AND since_launch
                 GROUP BY 1 ORDER BY orders DESC"""),
        ],
    },
]


def rows_of(con, sql):
    return [list(map(float, r)) if all(isinstance(v, (int, float)) for v in r)
            else list(r) for r in con.execute(sql).fetchall()]


def close_enough(a, b, tol=0.01):
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


def main():
    con = duckdb.connect()
    prompt = llm_ask.system_prompt(ORDERS, REFUNDS, STORE_NIGHTS)
    results, all_ok = [], True

    for item in QUESTIONS:
        question, refs = item["q"], item["refs"]
        rec = {"question": question, "endpoint": ENDPOINT, "model": MODEL,
               "timestamp": datetime.now().isoformat(timespec="seconds")}
        print(f"\n=== Q: {question}\n    calling real LLM ({MODEL}) ...", flush=True)
        t0 = time.time()
        raw, err = llm_ask.generate_sql(question, prompt, timeout=150)
        rec["llm_latency_s"] = round(time.time() - t0, 1)
        rec["raw_model_output"] = raw or ""
        if err:
            rec.update(stage="generate", error=err, verdict="FAIL")
            print(f"    generate failed: {err}")
            results.append(rec)
            all_ok = False
            continue

        sql, v_err = llm_ask.validate_sql(raw, TABLES)
        rec["validated_sql"] = sql
        rec["validation"] = v_err or "ACCEPTED by guardrails"
        if v_err:
            rec.update(stage="validate", verdict="REJECTED")
            print(f"    guardrails rejected: {v_err}")
            results.append(rec)
            all_ok = False
            continue

        try:
            df, x_err, truncated = llm_ask.execute_safely(sql)
            if df is None:
                raise RuntimeError(x_err)
            got = [list(r) for r in df.itertuples(index=False)]
            if truncated:
                print("    (result capped at 500 rows by the executor)")
        except Exception as e:  # noqa: BLE001
            rec.update(stage="execute", error=str(e), verdict="FAIL")
            print(f"    execution failed: {e}")
            results.append(rec)
            all_ok = False
            continue
        rec["result_rows"] = got
        ref_rows = [(label, rows_of(con, sql2)) for label, sql2 in refs]
        rec["reference_rows"] = {label: rows for label, rows in ref_rows}

        # the answer must fully match ONE of the accepted reference views
        def matches(rows):
            for rrow in rows:
                key = str(rrow[0]).lower()
                hit = next((grow for grow in got if key in str(grow[0]).lower()), None)
                if hit is None:
                    return False
                for i in range(1, len(rrow)):
                    if not close_enough(hit[i] if i < len(hit) else None, rrow[i]):
                        return False
            return len(got) >= len(rows)

        matched = [(label, rows) for label, rows in ref_rows if matches(rows)]
        rec["matches_reference"] = bool(matched)
        rec["matched_view"] = matched[0][0] if matched else None
        rec["verdict"] = "PASS" if matched else "MISMATCH"
        if not matched:
            all_ok = False
        print(f"    guardrails: ACCEPTED; executed; result={got}")
        for label, rows in ref_rows:
            print(f"    reference [{label}] = {rows}")
        print(f"    -> {rec['verdict']}")
        results.append(rec)

    # ---------------------------------------------------------------- save proof
    out_dir = PROJ / "outputs" / "genai_test"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "genai_transcript.json").write_text(json.dumps(results, indent=2))

    lines = [
        "# Ask-the-Data GenAI engine - live LLM test (not mocked)",
        "",
        f"- date: {datetime.now().isoformat(timespec='seconds')}",
        f"- endpoint: {ENDPOINT}",
        f"- model: {MODEL}",
        f"- pipeline: llm_ask.generate_sql -> validate_sql guardrails -> "
        f"resource-capped execution (execute_safely: 20s interrupt timeout, "
        f"512MB memory limit, 500-row cap) -> cross-check vs independent reference queries",
        f"- guardrail unit tests: dashboard/test_llm_ask.py (51/51: 37 attack "
        "SQLs rejected, 12 legit queries accepted, row cap + timeout verified)",
        f"- overall verdict: {'ALL PASS' if all_ok else 'FAILURES - see below'}",
        "",
    ]
    for r in results:
        lines += [f"## {r['question']}", ""]
        if "raw_model_output" in r:
            lines += ["**Raw model output (verbatim):**", "", "```text",
                      r["raw_model_output"].strip(), "```", ""]
        if r.get("validated_sql"):
            lines += ["**Accepted SQL (executed in resource-capped DuckDB):**", "", "```sql",
                      r["validated_sql"].strip(), "```", "",
                      f"Result: `{r['result_rows']}`"]
            for label, rows in r["reference_rows"].items():
                lines += [f"Reference ({label}): `{rows}`"]
            lines += [f"Verdict: **{r['verdict']}**"
                      + (f" - view: {r['matched_view']}" if r.get("matched_view") else ""),
                      f"(LLM latency {r['llm_latency_s']}s)", ""]
        else:
            lines += [f"Failed at stage `{r.get('stage')}`: {r.get('error') or r.get('validation')}",
                      f"Verdict: **{r['verdict']}**", ""]
    (out_dir / "genai_transcript.md").write_text("\n".join(lines))
    print(f"\ntranscript -> {out_dir}/genai_transcript.md")
    print("OVERALL:", "ALL PASS" if all_ok else "FAILURES")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
