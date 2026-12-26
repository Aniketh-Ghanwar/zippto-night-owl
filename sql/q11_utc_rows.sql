-- Q11. How many raw rows have timestamps in UTC?
-- legacy_pos exports end with 'Z' (UTC); app rows are naive local time (IST).
SELECT COUNT(*) AS utc_rows,
       COUNT(DISTINCT source_system) AS source_systems_on_utc
FROM read_csv('data/raw/orders.csv', all_varchar=true)
WHERE ends_with(created_at, 'Z');
