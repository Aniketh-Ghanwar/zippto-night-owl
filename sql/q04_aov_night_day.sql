-- Q4. Average order value (GMV) of night vs day orders since launch.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*)            AS orders,
       ROUND(AVG(gmv), 2)  AS aov_gmv
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY 1
ORDER BY 1 DESC;
