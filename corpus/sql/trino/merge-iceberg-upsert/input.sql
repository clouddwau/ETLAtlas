MERGE INTO mart.customer_summary AS t
USING (
    SELECT c.customer_id, c.name, c.region,
           sum(o.amount) AS lifetime_amount,
           CAST(count(o.order_id) AS integer) AS order_count,
           max(o.order_date) AS last_order_date
    FROM staging.customers c
    LEFT JOIN sales.orders o ON o.customer_id = c.customer_id
    GROUP BY c.customer_id, c.name, c.region
) AS s
ON t.customer_id = s.customer_id
WHEN MATCHED AND s.order_count = 0 THEN
    DELETE
WHEN MATCHED THEN
    UPDATE SET name = s.name, region = s.region, lifetime_amount = s.lifetime_amount,
               order_count = s.order_count, last_order_date = s.last_order_date
WHEN NOT MATCHED THEN
    INSERT (customer_id, name, region, lifetime_amount, order_count, last_order_date)
    VALUES (s.customer_id, s.name, s.region, s.lifetime_amount, s.order_count, s.last_order_date);
