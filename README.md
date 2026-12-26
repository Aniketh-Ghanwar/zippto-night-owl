# Zippto Night Owl - are late-night orders making or losing money?

Data Analyst (Gen AI) build - Zippto 10-minute grocery, midnight-to-4 AM delivery case.

**The answer in one line:** the night *order* earns Rs 48.71 before fixed costs, but the
Rs 2,300-per-store-per-night fixed cost lands on too few orders (524/night vs 755 needed),
so the night loses **Rs 21.52 per order** while the day earns **Rs 97.17**. The fix is not
"shut it down": charge the Rs 25 night fee and consolidate Gurugram/Hyderabad from 4 night
stores to 2, and the night flips to roughly **+Rs 1.5 lakh per 8 weeks**.

| Deliverable | Where |
|---|---|
| Report (PDF) | [`report/zippto_night_owl_report.pdf`](report/zippto_night_owl_report.pdf) |
| CFO memo (1 page) | [`report/cfo_memo.pdf`](report/cfo_memo.pdf) |
| Dashboard | [`dashboard/app.py`](dashboard/app.py) - run locally or deploy on Streamlit Cloud |
| The 12 answers + queries | [`outputs/answers_table.md`](outputs/answers_table.md) and [`sql/`](sql) |
| Data quality log | [`data/quality/data_quality_log.csv`](data/quality/data_quality_log.csv) |
| Narrative notebook | [`notebooks/zippto_analysis.ipynb`](notebooks/zippto_analysis.ipynb) |

## Repo layout

```
zippto-night-owl/
├── src/                     # the pipeline, in running order
│   ├── 01_clean_data.py     # fixes the 5 planted issues, writes parquet + quality log (with assertions)
│   ├── 02_answer_questions.py  # runs sql/q01-q12, builds the answer table
│   ├── 03_unit_economics.py # margin build-up by band / city / hour / experiment group
│   ├── 04_experiment.py     # randomisation checks, effects + CIs, novelty analysis
│   ├── 05_bonus.py          # day-spillover test + 4-week night demand forecast
│   ├── 06_scenarios.py      # the five CFO options priced on the same 8-week frame
│   └── 07_make_charts.py    # every chart in the report
├── sql/                     # one DuckDB file per business question (q01 ... q12)
├── notebooks/               # the narrative version, executed end to end
├── dashboard/               # Streamlit app + llm_ask.py (GenAI SQL engine) + requirements
│   └── test_llm_ask.py     # guardrail tests: 37 attacks rejected, 12 legit queries pass,
│                            # + execution caps (row cap, interrupt timeout) verified
├── tests/                   # live end-to-end GenAI test + optional local LLM shim
├── data/
│   ├── raw/                 # NOT committed - download the dataset zip and unzip here
│   ├── clean/               # cleaned parquet, committed (the dashboard reads these)
│   └── quality/             # data_quality_log.csv + cleaning_summary.json
├── outputs/                 # answer tables, margin/experiment/forecast CSVs, charts,
│                            # and genai_test/ - the recorded live LLM proof
└── report/                  # the report PDF, the CFO memo, and the cover source
```

## Reproduce everything (~2 minutes)

```bash
# 1. get the data (the link from the brief) into data/raw/
#    unzip zippto_night_owl_v1.1.zip so that orders.csv etc. sit in data/raw/
python src/01_clean_data.py
python src/02_answer_questions.py
python src/03_unit_economics.py
python src/04_experiment.py
python src/05_bonus.py
python src/06_scenarios.py
python src/07_make_charts.py
```

Python deps: everything is in the root [`requirements.txt`](requirements.txt)
(`pandas duckdb pyarrow matplotlib scipy numpy streamlit plotly requests`; add
`nbformat nbclient jupyter` if you re-run the notebook). The **raw dataset is not
committed** - download it from the link in the brief and unzip it into `data/raw/`
before step 1; everything after that is reproducible byte-for-byte (seeded bootstrap,
ordered joins).

## Dashboard

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

Tabs: **Overview** (orders, GMV, AOV, margin/order, repeat rate, on-time %, weekly trend,
hour profile, city drill-down to store level), **Unit economics** (margin by band/city/hour,
store-night utilisation), **Experiment** (group comparison, weekly novelty), **Night
forecast**, and **Ask the data** with two engines:

- **Rule-based (offline, default):** a deterministic keyword interpreter that builds the
  DuckDB query and always shows the SQL it ran.
- **GenAI (`dashboard/llm_ask.py`):** sends the question to any OpenAI-compatible
  chat-completions endpoint; the model sees only the table schemas and returns DuckDB SQL.
  Before local execution the SQL passes hardened guardrails:
  - exactly one statement (no `;`), no comments or dollar-quoted strings,
    must start with SELECT or WITH, write/DDL/system keywords rejected;
  - **function allowlist**: only read-only SQL functions are accepted, so
    `read_csv`/`read_text`/`glob`/`parquet_scan`/`query_table`/`current_setting`/
    `duckdb_tables`/... are all rejected;
  - **exact data-source allowlist**: `read_parquet` is only accepted with one of the
    three project files as a plain literal string - no concatenation, no wildcards,
    no URLs, no extra arguments;
  - any other quoted string that looks like a path must also be one of those exact
    files, which closes the `FROM '/etc/passwd'` direct-table hole;
  - `WITH RECURSIVE` and cross joins (several tables with no JOIN/UNION, or an
    explicit `CROSS JOIN`) are rejected, so unbounded or explosive queries never
    reach the engine.

  Execution is resource-capped on top of the validator (`llm_ask.execute_safely`):
  a 20-second interrupt-based timeout, a 512 MB DuckDB memory limit, 2 threads,
  and a 500-row result cap - a runaway query is stopped, never hangs the app.

  Falls back to the rule-based engine if validation fails or no key is set.

  Security tests: `python dashboard/test_llm_ask.py` - 51/51 checks: 37 attack
  SQLs (path traversal, substring tricks, alternative readers, multi-statement,
  comment injection, catalog helpers, recursive CTEs, cross joins, ...) are
  rejected, 12 realistic queries pass, and the executor caps a 2,000-row result
  to 501 rows and interrupts a runaway cross join.

  Live test (not mocked): `python tests/genai_test.py` asks real questions, runs
  the generated SQL in DuckDB and cross-checks the answers against independent
  reference queries. The recorded run (`outputs/genai_test/genai_transcript.md`)
  passes both questions - the model's SQL reproduces the report's headline night
  margin of Rs -21.52 per order and the per-city night order counts exactly.

Enable the GenAI engine with either:

```toml
# Streamlit Cloud: app Settings -> Secrets (or .streamlit/secrets.toml locally)
llm_api_key = "sk-..."            # required
llm_base_url = "https://api.openai.com/v1"   # any OpenAI-compatible endpoint
llm_model = "gpt-4o-mini"
```

```bash
# or locally
export LLM_API_KEY="sk-..." LLM_BASE_URL="https://api.openai.com/v1" LLM_MODEL="gpt-4o-mini"
```

To run the live end-to-end test against any provider (writes the proof into
`outputs/genai_test/`):

```bash
export LLM_API_KEY="sk-..." LLM_BASE_URL="https://api.openai.com/v1" LLM_MODEL="gpt-4o-mini"
python tests/genai_test.py
```

With no key the app silently runs the rule-based engine - the deployed dashboard works
out of the box.

To deploy the live link on Streamlit Community Cloud: New app -> this repo ->
main file path `dashboard/app.py`. The clean parquet files are committed and the root
`requirements.txt` lists every dependency, so the app needs no other setup.

## Headline numbers (since launch = 28 Sep 2026, night = 00:00-04:00 IST)

- **Data quality:** 340,249 raw rows -> 316,981 delivered orders; 3,685 duplicate rows
  removed (1,543 orders double-logged across app+legacy_pos, 2,142 twice in one system;
  all 3,685 pairs verified to agree on every business column after normalisation),
  102,224 UTC timestamps, 917 test orders, 102,359 misspelled city rows and 10,005
  refunds fixed and logged.
- **The 12 answers:** 16.89% of orders are night; night AOV Rs 475.08 vs day Rs 575.30;
  on-time 80.31% vs 66.58%; night margin **-Rs 21.52/order** (day +97.17), worst city
  Hyderabad (-52.14); night repeat rate 85.72%; refunds 2.72% vs 1.81%; experiment lift
  +14.9% (0.747 vs 0.650 night orders per user).
- **Experiment:** randomisation clean, effect real but all frequency (conversion p = 0.38),
  decaying +37% -> ~0% by week 16 (novelty), no day spillover, and it *reduced* total
  variable margin per user by Rs 7.47 (p = 0.02).
- **Bonus:** night users do NOT order more during the day (p = 0.28); 4-week forecast
  ~480 night orders/night vs 755 break-even at current pricing.
