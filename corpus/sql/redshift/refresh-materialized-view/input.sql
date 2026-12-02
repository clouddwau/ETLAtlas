CREATE MATERIALIZED VIEW dw.mv_daily_region AS
SELECT o.order_date, c.region, SUM(o.amount) AS total_amount, COUNT(*) AS order_count
FROM stg.orders o
JOIN stg.customers c ON c.customer_id = o.customer_id
GROUP BY o.order_date, c.region;
REFRESH MATERIALIZED VIEW dw.mv_daily_region;
INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
SELECT order_date, region, total_amount, order_count
FROM dw.mv_daily_region
WHERE order_date = CURRENT_DATE - 1;
