-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked.
-- Refunds are linked to the ORIGINAL order, so they inherit its city and launch flag.
WITH delivered_since_launch AS (
    SELECT city, order_id, gmv
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
refunds_since_launch AS (
    SELECT order_city AS city, SUM(refund_amount) AS refund_total
    FROM read_parquet('data/clean/refunds.parquet')
    WHERE order_since_launch
    GROUP BY order_city
)
SELECT d.city,
       ROUND(SUM(d.gmv), 2)                     AS gmv,
       ROUND(COALESCE(r.refund_total, 0), 2)    AS refunds,
       ROUND(SUM(d.gmv) - COALESCE(r.refund_total, 0), 2) AS net_gmv,
       RANK() OVER (ORDER BY SUM(d.gmv) - COALESCE(r.refund_total, 0) DESC) AS rank
FROM delivered_since_launch d
LEFT JOIN refunds_since_launch r USING (city)
GROUP BY d.city, r.refund_total
ORDER BY rank;
