INSERT INTO dw.daily_sales (order_date, region, total_amount)
SELECT o.order_date, REPLACE(c.region, '\', '/'), SUM(o.amount)
FROM dbo.orders AS o JOIN dbo.customers AS c ON c.customer_id = o.customer_id
GROUP BY o.order_date, REPLACE(c.region, '\', '/');
DELETE FROM dw.daily_sales WHERE region LIKE '%\';
