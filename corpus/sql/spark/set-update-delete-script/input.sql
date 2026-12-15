SET spark.sql.shuffle.partitions = 8;

UPDATE mart.customer_summary
SET lifetime_amount = 0, order_count = 0
WHERE last_order_date < DATE '2024-01-01';

DELETE FROM staging.orders
WHERE status = 'cancelled';
