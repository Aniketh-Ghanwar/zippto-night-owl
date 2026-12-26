# Ask-the-Data GenAI engine - live LLM test (not mocked)

- date: 2026-12-26T19:38:37
- endpoint: http://127.0.0.1:8622/v1
- model: glm-4-plus
- pipeline: llm_ask.generate_sql -> validate_sql guardrails -> resource-capped execution (execute_safely: 20s interrupt timeout, 512MB memory limit, 500-row cap) -> cross-check vs independent reference queries
- guardrail unit tests: dashboard/test_llm_ask.py (51/51: 37 attack SQLs rejected, 12 legit queries accepted, row cap + timeout verified)
- overall verdict: FAILURES - see below

## What was the average contribution margin per delivered order for night orders versus day orders, across all cities and the whole period?

**Raw model output (verbatim):**

```text

```

Failed at stage `generate`: API call failed: 500 Server Error: Internal Server Error for url: http://127.0.0.1:8622/v1/chat/completions
Verdict: **FAIL**

## How many night orders were delivered per city since the night launch (the since_launch flag)?

**Raw model output (verbatim):**

```text

```

Failed at stage `generate`: API call failed: 500 Server Error: Internal Server Error for url: http://127.0.0.1:8622/v1/chat/completions
Verdict: **FAIL**
