-- Q10. How many duplicate order rows did you remove?
-- Counted on the RAW file: extra rows that share an order_id with another row.
-- (The cleaning pipeline removes test rows first, so its dedup step removes 3,685;
--  the other 17 copies were copies of test rows already deleted.)
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_in_raw
FROM read_csv('data/raw/orders.csv', all_varchar=true);
