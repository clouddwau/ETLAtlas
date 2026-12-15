INSERT OVERWRITE dw.daily_sales
SELECT o.order_date, c.region,
       SUM(CASE WHEN o.status = 'paid' THEN amount*100 ELSE 0 END) AS total_amount,
       COUNT(*) AS order_count
FROM (SELECT * FROM stg.orders VERSION AS OF 0) AS o
JOIN stg.customers AS c ON c.customer_id = o.customer_id
JOIN (VALUES ('paid'), ('shipped')) AS s(status) ON o.status = s.status
GROUP BY o.order_date, c.region;
INSERT OVERWRITE DIRECTORY '/tmp/export/daily_sales'
USING parquet
SELECT order_date, region, total_amount FROM dw.daily_sales;
OPTIMIZE dw.daily_sales ZORDER BY (region);
