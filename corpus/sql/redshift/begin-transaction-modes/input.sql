BEGIN READ WRITE;
DELETE FROM dw.daily_sales WHERE order_date = CURRENT_DATE - 1;
INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
FROM stg.orders o
JOIN stg.customers c ON c.customer_id = o.customer_id
WHERE o.order_date = CURRENT_DATE - 1
GROUP BY o.order_date, c.region;
END;
BEGIN ISOLATION LEVEL SERIALIZABLE READ ONLY;
SELECT region, SUM(total_amount) AS total_amount FROM dw.daily_sales GROUP BY region;
COMMIT;
