-- Q9. Refund rate (refunded GMV as % of GMV), night vs day, since launch.
-- Refunds are attributed to the ORIGINAL order's hour band (the refund row
-- itself is stamped ~6h after the order and would land in the wrong band 43% of the time).
WITH gmv_by_band AS (
    SELECT is_night, SUM(gmv) AS gmv
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
    GROUP BY is_night
),
refunds_by_band AS (
    SELECT order_is_night AS is_night, SUM(refund_amount) AS refunded
    FROM read_parquet('data/clean/refunds.parquet')
    WHERE order_since_launch
    GROUP BY order_is_night
)
SELECT CASE WHEN g.is_night THEN 'night' ELSE 'day' END AS band,
       ROUND(g.gmv, 2)      AS gmv,
       ROUND(r.refunded, 2) AS refunded_gmv,
       ROUND(100.0 * r.refunded / g.gmv, 2) AS refund_rate_pct
FROM gmv_by_band g
JOIN refunds_by_band r USING (is_night)
ORDER BY g.is_night DESC;
