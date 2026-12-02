INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
FROM stg.orders AS o
JOIN(SELECT customer_id, region FROM stg.customers WHERE region IS NOT NULL) AS c
  ON c.customer_id = o.customer_id
WHERE o.amount>(SELECT AVG(amount) FROM stg.orders)
GROUP BY o.order_date, c.region
SELECT(SELECT COUNT(*) FROM dw.daily_sales) AS row_count
