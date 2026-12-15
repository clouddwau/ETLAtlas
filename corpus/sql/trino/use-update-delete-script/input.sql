USE iceberg.sales;

UPDATE mart.customer_summary
SET lifetime_amount = 0, order_count = 0
WHERE customer_id NOT IN (SELECT customer_id FROM orders);

DELETE FROM staging.orders
WHERE order_id IN (SELECT order_id FROM orders);
