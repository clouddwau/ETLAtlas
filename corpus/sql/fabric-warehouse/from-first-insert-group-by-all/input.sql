FROM lakehouse_raw.dbo.orders AS o
SELECT o.order_id, o.amount
WHERE o.status = 'open';

INSERT INTO dw.daily_sales
FROM lakehouse_raw.dbo.orders AS o
JOIN lakehouse_raw.dbo.customers AS c ON c.customer_id = o.customer_id
SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
GROUP BY ALL;
