# SQL queries - the 12 business questions

One file per question, DuckDB dialect, runnable from the repo root after cleaning:

```
python src/02_answer_questions.py        # runs every q*.sql and builds outputs/answers_table.csv
```

or interactively:

```
duckdb
.open
.read sql/q06_margin_night_day.sql
```

Conventions used everywhere:
- `data/clean/orders.parquet` holds one row per real order (test rows, duplicates removed),
  with `status` = DELIVERED / CANCELLED, IST timestamps, canonical cities, and per-order
  economics columns (`net_revenue`, `rider_cost`, `packaging_cost`).
- `data/clean/refunds.parquet` holds one row per refund, linked to the original order,
  with the original order's hour band (`order_is_night`) and launch flag (`order_since_launch`).
- `data/clean/store_nights.parquet` holds one row per night-enabled store per night
  (Rs 2,300 each), including store-nights with zero orders - this is how the fixed
  night store cost enters the margin build-up.
- "Since launch" = `since_launch` = created_at >= 2026-09-28 00:00 IST.
- "Night" = `is_night` = hour 00:00-03:59 IST.
