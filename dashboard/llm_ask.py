"""
LLM-powered "ask the data" for the Zippto dashboard (GenAI mode).

Sends the question to any OpenAI-compatible chat-completions endpoint
(OpenAI, Groq, OpenRouter, z.ai, ...) and gets DuckDB SQL back. The SQL is
then validated by hard guardrails and executed locally with DuckDB - the
model never touches the data, only the schema:

  1. strip markdown fences; exactly ONE statement (no ';'), no comments
  2. must start with SELECT or WITH; hard blocklist of DDL/system keywords
  3. every function call must be on an allowlist of read-only SQL functions,
     so read_csv / read_text / glob / parquet_scan / query / env / ... all fail
  4. read_parquet is only accepted with an EXACT allowlisted literal path as
     its single argument - no concatenation, no wildcards, no URLs, no extra args
  5. any other quoted string that looks like a path must ALSO be one of those
     exact literals, which closes the `FROM '/etc/passwd'` direct-table hole
  6. WITH RECURSIVE and cross joins are rejected (unbounded / explosive
     queries never reach the engine)
  7. execution is resource-capped: 20 s interrupt-based timeout, 512 MB
     DuckDB memory limit, 500-row result cap (execution_safely)

Guardrails are unit-tested in dashboard/test_llm_ask.py: 37 attack SQLs are
rejected (path traversal, alternative readers, multi-statement, comments,
recursive CTEs, cross joins, ...), 12 realistic queries pass, and the executor's
row cap and interrupt timeout are verified - 51/51 checks.
A recorded end-to-end run with a real LLM is kept in outputs/genai_test/.

Configuration (st.secrets on Streamlit Cloud, env vars locally):
  LLM_API_KEY    required to enable the mode
  LLM_BASE_URL   default https://api.openai.com/v1
  LLM_MODEL      default gpt-4o-mini

With no key the dashboard silently uses the deterministic rule-based
interpreter in app.py, so the deployed app always works.
"""
import re
import threading

from sqlglot import exp, parse_one
from sqlglot.errors import ParseError

import duckdb
import requests

# --------------------------------------------------------------------------
# schema shown to the model: tables, columns, business definitions
ORDERS_COLS = [
    "order_id", "customer_id", "store_id", "rider_id", "city", "store_city",
    "created_ist", "hour", "hour_band", "is_night", "date", "week_start", "week_num",
    "since_launch", "status", "gmv", "discount", "delivery_fee", "promo_code",
    "promised_minutes", "delivered_minutes", "on_time", "night_enabled",
    "experiment_group", "net_revenue", "rider_cost", "packaging_cost",
]
REFUNDS_COLS = [
    "order_id", "orig_order_id", "customer_id", "order_city", "created_ist",
    "refund_amount", "order_created_ist", "order_hour", "order_is_night",
    "order_since_launch",
]
STORE_NIGHTS_COLS = ["store_id", "date", "city", "orders", "night_store_cost"]


def system_prompt(orders_path: str, refunds_path: str, store_nights_path: str) -> str:
    return f"""You translate business questions into ONE DuckDB SQL query.

The DuckDB session has NO catalog tables. Each "table" below is a parquet
file that you MUST open inline with read_parquet(), using the EXACT literal
path shown (never abbreviate it, never invent a different path):

1. orders:      FROM read_parquet('{orders_path}')
   columns: {", ".join(ORDERS_COLS)}
   - one row per delivered or cancelled order; status is 'DELIVERED' or 'CANCELLED'
   - gmv, discount, delivery_fee, net_revenue, rider_cost, packaging_cost are rupees
   - net_revenue = 22% x (gmv - discount) + delivery_fee (already computed)
   - hour is 0-23 IST; is_night = hour < 4 (00:00-04:00 service window)
   - hour_band in ('Night (00-04)', 'Morning (04-12)', 'Afternoon (12-18)', 'Evening (18-24)')
   - week_num 1-16 (week 1 = Mon 3 Aug 2026); since_launch = on/after 28 Sep 2026
   - experiment_group in ('control', 'free_delivery'); on_time is TRUE/FALSE, NULL for cancelled
   - NOTE: orders has NO store-cost column. The fixed night store cost lives only in store_nights.
2. refunds:     FROM read_parquet('{refunds_path}')
   columns: {", ".join(REFUNDS_COLS)}
   - one row per refund, orig_order_id links to orders.order_id
   - refund_amount is positive rupees; order_* columns describe the ORIGINAL order
3. store_nights: FROM read_parquet('{store_nights_path}')
   columns: {", ".join(STORE_NIGHTS_COLS)}
   - one row per night-enabled store per calendar night; night_store_cost = 2300 rupees (fixed)
   - join to orders ON store_id AND date; divide the joined store cost by the
     store's night order count if you allocate it per order

Rules:
- NEVER write `FROM orders` or `JOIN store_nights` - those names are not
  queryable. Always use the full read_parquet('<path>') form shown above.
- Unless the question says otherwise, filter status = 'DELIVERED'.
- Contribution margin per order = (SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)) / COUNT(*).
  For night orders the fixed night_store_cost from store_nights may also be relevant - say which view you use.
- Use only standard read-only SQL (SELECT/WITH, aggregates, CASE, joins). One statement.
- Output ONLY the SQL in a ```sql fence. No prose. One statement. Start with SELECT or WITH.
- Do not invent columns or tables. Do not read any file other than the three paths above."""


# Functions the generated SQL may call. Read-only analytics only: anything not
# on this list (read_csv, read_text, glob, parquet_scan, query, query_table,
# env, current_setting, duckdb_tables, ...) is rejected.
ALLOWED_FUNCTIONS = {
    # aggregates
    "count", "sum", "avg", "min", "max", "median", "mode", "stddev_pop",
    "stddev_samp", "var_pop", "var_samp", "covar_pop", "covar_samp", "corr",
    "regr_slope", "regr_intercept", "regr_r2", "quantile_cont", "quantile_disc",
    "approx_count_distinct", "any_value", "arg_max", "arg_min", "first", "last",
    "string_agg", "list", "array_agg", "bool_and", "bool_or",
    # numeric / conditional
    "round", "abs", "ceil", "ceiling", "floor", "sqrt", "power", "pow", "ln",
    "log", "log10", "exp", "sign", "mod", "greatest", "least", "coalesce",
    "nullif", "ifnull", "unnest",
    # strings / time
    "lower", "upper", "length", "strlen", "substr", "substring", "left", "right",
    "trim", "ltrim", "rtrim", "position", "strpos", "starts_with", "ends_with",
    "split_part", "concat", "concat_ws", "strftime", "strptime", "date_trunc",
    "date_part", "date_diff", "last_day", "epoch", "to_timestamp", "weekday",
    "year", "month", "day", "hour", "minute", "second",
    # window
    "row_number", "rank", "dense_rank", "lag", "lead", "ntile",
    # casting (type names take parentheses in CAST(x AS DECIMAL(10,2))
    "cast", "try_cast", "decimal", "numeric", "varchar", "char", "int",
    "integer", "bigint", "smallint", "tinyint", "hugeint", "double", "float",
    "real", "timestamp", "date", "time", "interval", "boolean",
}
FORBIDDEN_KEYWORDS = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|replace|truncate|pragma|"
    r"attach|detach|install|load|copy|export|import|call|checkpoint|vacuum|"
    r"analyze|summarize|prepare|execute|declare|begin|commit|rollback|use|set|"
    r"recursive)\b",
    re.IGNORECASE)
CROSS_JOIN = re.compile(r"\bcross\s+join\b", re.IGNORECASE)
JOIN_OR_SETOP = re.compile(r"\b(join|union)\b", re.IGNORECASE)
FUNC_CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(")
# keywords that may legitimately precede a parenthesised expression/subquery
# (`WITH t AS (...)`, `OVER (...)`, `IN (...)`). They are NOT function calls.
KEYWORDS_BEFORE_PAREN = {
    "as", "over", "using", "on", "and", "or", "not", "in", "when", "then",
    "else", "end", "by", "where", "from", "group", "order", "limit",
    "offset", "distinct", "case", "cross", "inner", "full", "outer", "join",
    "union", "all", "values", "exists", "between", "is", "like", "with",
    "asc", "desc", "select", "filter", "within",
}
SINGLE_QUOTED = re.compile(r"'([^']*)'")
PATHY_SUFFIX = (".parquet", ".csv", ".json", ".txt", ".db", ".sqlite", ".duckdb")
MAX_SQL_CHARS = 4000


def validate_sql(sql: str, allowed_paths) -> tuple[str, str]:
    """Validate LLM-written SQL against the project guardrails.

    ``allowed_paths`` is the EXACT list of parquet paths the query may read
    (the three project tables). Returns (clean_sql, '') if acceptable,
    else ('', human-readable reason).
    """
    if not sql or not sql.strip():
        return "", "the model returned an empty answer"
    # 1. strip markdown fences if present, then ONE trailing semicolon
    fence = re.search(r"```(?:sql)?\s*(.*?)```", sql, re.DOTALL | re.IGNORECASE)
    clean = (fence.group(1) if fence else sql).strip().rstrip(";").strip()
    low = clean.lower()
    if len(clean) > MAX_SQL_CHARS:
        return "", f"query is longer than {MAX_SQL_CHARS} characters"
    if not low.startswith(("select", "with")):
        return "", "query must start with SELECT or WITH"
    if ";" in clean:
        return "", "only one statement is allowed"
    if "--" in clean or "/*" in clean or "$$" in clean:
        return "", "comments and dollar-quoted strings are not allowed"
    if low.startswith("with recursive") or FORBIDDEN_KEYWORDS.search(
            SINGLE_QUOTED.sub("''", clean).lower()):
        return "", "query contains a write/DDL/system/recursive keyword"
    if CROSS_JOIN.search(SINGLE_QUOTED.sub("''", clean)):
        return "", "CROSS JOIN is not allowed (accidental row explosions)"

    # blank out single-quoted strings before keyword/function scanning so that
    # literals like 'Morning (04-12)' or 'ORDER BY 1' are never parsed as code
    stripped = SINGLE_QUOTED.sub("''", clean)

    # every function call must be on the read-only allowlist
    for m in FUNC_CALL.finditer(stripped):
        fn = m.group(1).lower()
        if fn in KEYWORDS_BEFORE_PAREN:
            continue
        if fn not in ALLOWED_FUNCTIONS and fn != "read_parquet":
            return "", f"function '{fn}' is not on the read-only allowlist"

    # 3. allowlist of exact data sources (paths are case-sensitive)
    allowed = sorted(set(allowed_paths), key=len, reverse=True)
    if not allowed:
        return "", "no data sources are configured"
    if not re.search(r"read_parquet\s*\(", stripped.lower()):
        return "", "query does not read any of the project tables"
    exact_reader = re.compile(
        r"read_parquet\s*\(\s*'(?:(?:" + "|".join(re.escape(p) for p in allowed) + r"))'\s*\)",
        re.IGNORECASE)
    n_calls = len(re.findall(r"read_parquet\s*\(", stripped.lower()))
    n_exact = len(exact_reader.findall(clean))
    if n_calls != n_exact:
        return "", ("every read_parquet() must be called with exactly one of "
                    "the project files, as a plain literal string")

        # Parse SQL and inspect every JOIN, including nested queries.
    # Reject comma joins and joins without an explicit ON or USING condition.
    try:
        parsed_sql = parse_one(clean, read="duckdb")
    except ParseError:
        return "", "SQL could not be parsed safely"

    for join in parsed_sql.find_all(exp.Join):
        join_kind = (join.args.get("kind") or "").upper()
        join_method = (join.args.get("method") or "").lower()

        has_condition = (
            join.args.get("on") is not None
            or bool(join.args.get("using"))
        )

        if (
            join_kind == "CROSS"
            or join_method == "comma"
            or not has_condition
        ):
            return "", (
                "CROSS joins and comma joins are not allowed. "
                "Every JOIN must have an explicit ON or USING condition."
            )

    # 4. any other quoted string that looks like a path must also be an
    #    allowlisted project file (blocks FROM '/etc/passwd' table refs, URLs)
    for m in SINGLE_QUOTED.finditer(clean):
        lit = m.group(1)
        if ("/" in lit or "\\" in lit or lit.lower().endswith(PATHY_SUFFIX)) \
                and lit not in allowed:
            return "", f"query references a file that is not a project table: {lit}"

    return clean, ""


# ------------------------------------------------------------ resource-capped execution
EXEC_TIMEOUT_S = 20          # interrupt-based hard limit per generated query
EXEC_MEMORY_LIMIT = "512MB"  # DuckDB memory limit for the generated query
EXEC_THREADS = 2             # cap CPU for the generated query
EXEC_MAX_ROWS = 501          # wrapper LIMIT: 500 rows shown + 1 to flag truncation


def execute_safely(sql: str, timeout_s: int = EXEC_TIMEOUT_S,
                   max_rows: int = EXEC_MAX_ROWS):
    """Run validated LLM SQL with hard resource caps (public-deployment safety).

    Returns (df, error, truncated). The query is wrapped in an outer
    LIMIT so at most ``max_rows`` rows come back, the connection gets a
    512 MB memory limit and 2 threads, and a watchdog interrupts the
    connection after ``timeout_s`` seconds.
    """
    con = duckdb.connect()
    timer = threading.Timer(timeout_s, con.interrupt)
    wrapped = f"SELECT * FROM ({sql}) AS _genai_q LIMIT {max_rows}"
    try:
        con.execute(f"SET memory_limit='{EXEC_MEMORY_LIMIT}'")
        con.execute(f"SET threads={EXEC_THREADS}")
        timer.start()
        df = con.execute(wrapped).fetchdf()
        return df, "", len(df) == max_rows
    except Exception as e:  # noqa: BLE001 - surfaced to the user in the UI
        msg = str(e)
        if "interrupt" in msg.lower() or "INTERRUPT" in msg:
            return None, (f"query exceeded the {timeout_s}s execution limit and "
                          "was stopped - add filters or aggregate more"), False
        return None, msg, False
    finally:
        timer.cancel()
        con.close()


def llm_settings() -> dict:
    """Resolve (api_key, base_url, model) from streamlit secrets, then env vars."""
    import os

    key = base = model = None
    try:
        import streamlit as st
        if "llm_api_key" in st.secrets:
            key = st.secrets["llm_api_key"]
            base = st.secrets.get("llm_base_url", base)
            model = st.secrets.get("llm_model", model)
    except Exception:
        pass
    key = key or os.environ.get("LLM_API_KEY")
    base = base or os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
    model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")
    base = base.rstrip("/")
    return {"key": key, "base": base, "model": model}


def generate_sql(question: str, schema_prompt: str, timeout: int = 45) -> tuple[str, str]:
    """Call the chat-completions endpoint. Return (raw_answer, error)."""
    cfg = llm_settings()
    if not cfg["key"]:
        return "", ("No LLM_API_KEY found. Add it to Streamlit secrets (app settings -> "
                    "Secrets) or export LLM_API_KEY locally, or use the rule-based engine.")
    try:
        r = requests.post(
            f"{cfg['base']}/chat/completions",
            headers={"Authorization": f"Bearer {cfg['key']}"},
            json={
                "model": cfg["model"],
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": schema_prompt},
                    {"role": "user", "content": question},
                ],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"], ""
    except requests.exceptions.Timeout:
        return "", "the model timed out - try again or simplify the question"
    except Exception as e:  # noqa: BLE001 - surfaced to the user in the UI
        return "", f"API call failed: {e}"
