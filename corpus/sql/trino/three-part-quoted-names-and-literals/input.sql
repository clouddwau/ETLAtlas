/* daily load */
INSERT INTO "iceberg"."mart"."daily_sales" ("order_date", "region", "total_amount", "order_count")
SELECT o."order_date", c."region", sum(o."amount"), CAST(count(*) AS integer) -- one row per day and region
FROM iceberg.sales.orders AS o
JOIN iceberg.sales.customers AS c ON c.customer_id = o.customer_id
WHERE c.name <> 'O''Brien' AND c.region <> U&'\00E9'
GROUP BY 1, 2;
