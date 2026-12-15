CREATE OR REPLACE MATERIALIZED VIEW dw.mv_region_totals AS
SELECT c.region, SUM(o.amount) AS total_amount, COUNT(*) AS order_count
FROM stg.orders AS o
JOIN stg.customers AS c ON c.customer_id = o.customer_id
GROUP BY c.region;
REFRESH MATERIALIZED VIEW dw.mv_region_totals;
