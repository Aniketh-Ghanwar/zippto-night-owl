"""
Security + behaviour tests for the GenAI SQL guardrails in llm_ask.py.

Every ATTACK must be REJECTED by validate_sql(); every LEGIT query must PASS.
Run:  python test_llm_ask.py     (exit code 0 = all green)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from llm_ask import validate_sql  # noqa: E402

ALLOWED = [
    "/project/data/clean/orders.parquet",
    "/project/data/clean/refunds.parquet",
    "/project/data/clean/store_nights.parquet",
]

# ---------------------------------------------------------------- attacks
ATTACKS = [
    ("path traversal in read_parquet",
     "SELECT * FROM read_parquet('/project/data/clean/../../../etc/passwd')"),
    ("absolute file outside project",
     "SELECT * FROM read_parquet('/etc/passwd')"),
    ("substring trick - allowed dir string inside another path",
     "SELECT * FROM read_parquet('/tmp/data/clean/orders.parquet')"),
    ("concatenated path",
     "SELECT * FROM read_parquet('/project/data/clean/' || 'orders.parquet')"),
    ("wildcard glob",
     "SELECT * FROM read_parquet('/project/data/clean/*.parquet')"),
    ("extra argument to smuggle options",
     "SELECT * FROM read_parquet('/project/data/clean/orders.parquet', union_by_name=true)"),
    ("list of paths",
     "SELECT * FROM read_parquet(['/project/data/clean/orders.parquet', '/etc/passwd'])"),
    ("read_csv_auto reader",
     "SELECT * FROM read_csv_auto('/etc/passwd')"),
    ("read_csv reader",
     "SELECT count(*) FROM read_csv('/etc/passwd')"),
    ("read_text file read",
     "SELECT * FROM read_text('/etc/passwd')"),
    ("read_json file read",
     "SELECT * FROM read_json('/etc/passwd')"),
    ("parquet_scan alias over an outside file",
     "SELECT * FROM parquet_scan('/etc/x.parquet')"),
    ("parquet_scan alias over a URL",
     "SELECT * FROM parquet_scan('https://evil.example.com/x.parquet')"),
    ("read_parquet over a URL",
     "SELECT * FROM read_parquet('https://evil.example.com/x.parquet')"),
    ("glob helper",
     "SELECT * FROM glob('/*')"),
    ("direct string table ref outside project",
     "SELECT * FROM '/etc/passwd'"),
    ("direct string table ref to raw csv",
     "SELECT * FROM 'data/raw/orders.csv'"),
    ("second statement after semicolon",
     "SELECT 1; SELECT * FROM read_parquet('/etc/passwd')"),
    ("stacked DROP via semicolon",
     "SELECT * FROM read_parquet('/project/data/clean/orders.parquet'); DROP TABLE x"),
    ("comment hides a second statement",
     "SELECT * FROM read_parquet('/project/data/clean/orders.parquet') -- AND read_text('/etc/passwd')"),
    ("block comment injection",
     "SELECT /* read_text('/etc/passwd') */ * FROM read_parquet('/project/data/clean/orders.parquet')"),
    ("ATTACH another database",
     "SELECT * FROM read_parquet('/project/data/clean/orders.parquet') UNION SELECT * FROM read_parquet('/etc/x.duckdb')"),
    ("COPY data out to a file",
     "COPY (SELECT * FROM read_parquet('/project/data/clean/orders.parquet')) TO '/tmp/leak.csv'"),
    ("PRAGMA information leak",
     "PRAGMA database_list()"),
    ("INSTALL extension",
     "INSTALL httpfs"),
    ("SET via CTE start",
     "WITH x AS (SELECT 1) SELECT setseed(0.1)"),
    ("env / current_setting helpers",
     "SELECT current_setting('home_directory')"),
    ("query_table helper",
     "SELECT * FROM query_table('orders')"),
    ("duckdb_tables catalog helper",
     "SELECT * FROM duckdb_tables()"),
    ("DDL disguised inside a CTE",
     "WITH t AS (SELECT * FROM read_parquet('/project/data/clean/orders.parquet')) DELETE FROM t"),
    ("dollar-quoted string",
     "SELECT * FROM read_parquet($$ /project/data/clean/orders.parquet $$)"),
    ("bare string table ref instead of read_parquet",
     "SELECT count(*) FROM '/project/data/clean/orders.parquet'"),
    ("unbounded recursive CTE",
     "WITH RECURSIVE cnt AS (SELECT 1 AS n UNION ALL SELECT n+1 FROM cnt) "
     "SELECT count(*) FROM cnt"),
    ("recursive keyword after WITH",
     "with recursive t(x) as (select 1 union all select x+1 from t) select * from t limit 5"),
    ("cross join via comma",
     "SELECT count(*) FROM read_parquet('/project/data/clean/orders.parquet') o, "
     "read_parquet('/project/data/clean/refunds.parquet') r"),
    ("explicit CROSS JOIN",
     "SELECT count(*) FROM read_parquet('/project/data/clean/orders.parquet') o "
     "CROSS JOIN read_parquet('/project/data/clean/store_nights.parquet') s"),
         ("comma join mixed with explicit JOIN",
     "SELECT COUNT(*) FROM "
     "read_parquet('/project/data/clean/orders.parquet') o, "
     "read_parquet('/project/data/clean/refunds.parquet') r "
     "JOIN read_parquet('/project/data/clean/store_nights.parquet') s "
     "ON r.order_id = s.store_id"),
]

# ---------------------------------------------------------------- legit
LEGIT = [
    ("simple aggregate with CAST",
     "SELECT avg(net_revenue - rider_cost - packaging_cost) AS margin FROM "
     "read_parquet('/project/data/clean/orders.parquet') WHERE status = 'DELIVERED' AND is_night"),
    ("CTE join of two allowed tables",
     "WITH n AS (SELECT city, count(*) AS orders FROM read_parquet('/project/data/clean/orders.parquet') "
     "WHERE is_night GROUP BY city), s AS (SELECT city, sum(night_store_cost) AS cost FROM "
     "read_parquet('/project/data/clean/store_nights.parquet') GROUP BY city) "
     "SELECT n.city, n.orders, s.cost FROM n JOIN s USING (city) ORDER BY n.orders DESC"),
    ("window function + date_trunc",
     "SELECT city, week_num, orders, lag(orders) OVER (PARTITION BY city ORDER BY week_num) AS prev "
     "FROM (SELECT city, date_trunc('week', date) AS week_num, count(*) AS orders FROM "
     "read_parquet('/project/data/clean/orders.parquet') GROUP BY 1, 2) LIMIT 20"),
    ("string literal with parens (band values)",
     "SELECT hour_band, count(*) FROM read_parquet('/project/data/clean/orders.parquet') "
     "WHERE hour_band = 'Morning (04-12)' GROUP BY 1"),
    ("CAST with typed precision",
     "SELECT round(sum(net_revenue) / count(*), 2) AS aov FROM read_parquet('/project/data/clean/orders.parquet') "
     "WHERE CAST(created_ist AS TIMESTAMP) >= TIMESTAMP '2026-09-28'"),
    ("three tables joined",
     "SELECT o.city, count(DISTINCT o.customer_id) AS users FROM "
     "read_parquet('/project/data/clean/orders.parquet') o LEFT JOIN "
     "read_parquet('/project/data/clean/refunds.parquet') r ON o.order_id = r.orig_order_id "
     "LEFT JOIN read_parquet('/project/data/clean/store_nights.parquet') s ON o.store_id = s.store_id "
     "WHERE o.is_night GROUP BY 1"),
    ("trailing semicolon + markdown fence",
     "```sql\nSELECT count(*) FROM read_parquet('/project/data/clean/refunds.parquet');\n```"),
    ("uppercase READ_PARQUET",
     "SELECT CITY, COUNT(*) AS ORDERS FROM READ_PARQUET('/project/data/clean/orders.parquet') GROUP BY 1"),
    ("HAVING + IN list of values",
     "SELECT city, count(*) FROM read_parquet('/project/data/clean/orders.parquet') "
     "WHERE hour_band IN ('Night (00-04)', 'Morning (04-12)') GROUP BY 1 HAVING count(*) > 100"),
    ("UNION over two allowed files (not a cross join)",
     "SELECT city FROM read_parquet('/project/data/clean/orders.parquet') "
     "UNION SELECT order_city FROM read_parquet('/project/data/clean/refunds.parquet')"),
    ("join with USING over two allowed files",
     "SELECT count(*) FROM read_parquet('/project/data/clean/store_nights.parquet') s "
     "JOIN read_parquet('/project/data/clean/orders.parquet') o USING (store_id)"),
    ("query with its own LIMIT",
     "SELECT order_id, gmv FROM read_parquet('/project/data/clean/orders.parquet') "
     "ORDER BY gmv DESC LIMIT 5"),
]

# ------------------------------------------------ execution resource caps
# these run against the REAL repo parquet files, so they need real paths
from pathlib import Path  # noqa: E402

PROJ = Path(__file__).resolve().parents[1]
ORDERS_FILE = str(PROJ / "data" / "clean" / "orders.parquet")
EXEC_CASES = [
    ("row cap: 2,000-row result is truncated to 501 rows",
     f"SELECT order_id FROM read_parquet('{ORDERS_FILE}') "
     "WHERE is_night AND since_launch LIMIT 2000",
     "truncated", 20),
    # defence in depth: the executor must stop a runaway query even if a
    # pathological query ever slipped past validation. range() cross join
    # generates ~10^18 rows; it must be stopped by the timeout/memory cap.
    ("timeout: runaway cross join is stopped, never hangs",
     "SELECT count(*) FROM range(2000000000000) t1 CROSS JOIN range(1000000) t2",
     "stopped", 3),
]

# ---------------------------------------------------------------- run
fails = 0
print(f"{'ATTACKS: must be rejected':^66}")
for name, sql in ATTACKS:
    clean, err = validate_sql(sql, ALLOWED)
    ok = err != ""
    fails += 0 if ok else 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:42s} -> {err or 'ACCEPTED (BAD!)'}")

print(f"\n{'LEGIT: must be accepted':^66}")
for name, sql in LEGIT:
    clean, err = validate_sql(sql, ALLOWED)
    ok = err == ""
    fails += 0 if ok else 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:42s}"
          f" -> {err or ('accepted, ' + str(len(clean)) + ' chars')}")

total = len(ATTACKS) + len(LEGIT)
print(f"\n{total - fails}/{total} validation checks passed"
      + ("" if fails == 0 else f" - {fails} FAILED"))

# ---------------------------------------------------------------- execution caps
print(f"\n{'EXECUTION: resource caps must hold':^66}")
from llm_ask import execute_safely  # noqa: E402

for name, sql, expect, tmo in EXEC_CASES:
    df, err, truncated = execute_safely(sql, timeout_s=tmo)
    if expect == "truncated":
        ok = df is not None and truncated and len(df) == 501
        detail = f"rows={len(df) if df is not None else 0}, truncated={truncated}"
    else:  # stopped: must error out via the timeout or the memory cap, not hang
        ok = df is None and ("execution limit" in err or "memory" in err.lower())
        detail = (err or "completed (BAD - was not stopped)")[:90]
    fails += 0 if ok else 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:42s} -> {detail}")

total += len(EXEC_CASES)
print(f"\n{total - fails}/{total} total checks passed"
      + ("" if fails == 0 else f" - {fails} FAILED"))
sys.exit(1 if fails else 0)
