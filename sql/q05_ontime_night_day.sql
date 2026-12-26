-- Q5. On-time % (delivered within the promised minutes) night vs day since launch.
-- Night orders promise 15 min, day orders promise 10 min.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*) AS orders,
       ROUND(100.0 * AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY 1
ORDER BY 1 DESC;
