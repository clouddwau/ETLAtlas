CREATE OR REPLACE TEMPORARY VIEW recent_orders AS
SELECT order_id, customer_id, order_date, amount, status
FROM sales.orders
WHERE order_date >= DATE '2024-01-01';

CREATE TABLE mart.orders_by_status
USING PARQUET
PARTITIONED BY (status)
AS
SELECT order_id, customer_id, order_date, amount, status
FROM recent_orders;

INSERT INTO mart.customer_summary (customer_id, lifetime_amount, last_order_date)
SELECT customer_id, SUM(amount), MAX(order_date)
FROM mart.orders_by_status
GROUP BY customer_id;
