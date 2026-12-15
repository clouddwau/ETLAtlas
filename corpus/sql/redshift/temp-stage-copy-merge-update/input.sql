BEGIN;
CREATE TEMP TABLE orders_load (LIKE stg.orders);
COPY orders_load
FROM 's3://contoso-lake/raw/orders/manifest.json'
IAM_ROLE 'arn:aws:iam::123456789012:role/etl-redshift'
MANIFEST
CSV IGNOREHEADER 1;
MERGE INTO stg.orders
USING orders_load AS s
ON orders.order_id = s.order_id
WHEN MATCHED THEN UPDATE SET customer_id = s.customer_id, order_date = s.order_date, amount = s.amount, status = s.status
WHEN NOT MATCHED THEN INSERT VALUES (s.order_id, s.customer_id, s.order_date, s.amount, s.status);
UPDATE stg.orders
SET status = 'void'
FROM raw.orders AS r
WHERE orders.order_id = r.order_id AND r.status = 'void';
COMMIT;
