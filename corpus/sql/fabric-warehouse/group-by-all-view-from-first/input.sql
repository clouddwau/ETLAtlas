CREATE VIEW dw.v_region_totals AS
SELECT c.region, SUM(o.amount) AS total_amount, COUNT(*) AS order_count
FROM stg.orders AS o
JOIN stg.customers AS c ON c.customer_id = o.customer_id
GROUP BY ALL;

FROM dw.v_region_totals
SELECT region, total_amount
WHERE total_amount > 1000;
