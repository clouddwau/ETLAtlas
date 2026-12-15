INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
SELECT o.order_date, c.region, o.amount, CAST(1 AS integer)
FROM sales.orders o
JOIN sales.customers c ON c.customer_id = o.customer_id
UNION ALL
SELECT * FROM (VALUES (DATE '2024-01-01', 'N/A', CAST(0 AS decimal(18,2)), 0)) AS v (order_date, region, total_amount, order_count);
