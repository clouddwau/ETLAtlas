CREATE TABLE dw.daily_sales
AS
SELECT o.order_date, c.region, SUM(o.amount) AS total_amount, COUNT(*) AS order_count
FROM lakehouse_raw.dbo.orders AS o
JOIN lakehouse_raw.dbo.customers AS c ON c.customer_id = o.customer_id
GROUP BY o.order_date, c.region;
