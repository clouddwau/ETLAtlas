INSERT INTO stg.orders (order_id, customer_id, order_date, amount, status)
SELECT o.order_id, o.customer_id, o.order_date, o.amount, o.status
FROM ods.orders@sales_link o
WHERE o.order_date >= DATE '2024-01-01';
