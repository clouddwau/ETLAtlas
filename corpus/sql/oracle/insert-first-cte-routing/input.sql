INSERT FIRST
  WHEN status = 'closed' THEN
    INTO stg.orders_closed (order_id, customer_id, order_date, amount)
    VALUES (order_id, customer_id, order_date, amount)
  WHEN amount >= 1000 THEN
    INTO stg.orders_big (order_id, customer_id, order_date, amount)
    VALUES (order_id, customer_id, order_date, amount)
  ELSE
    INTO stg.orders_open (order_id, customer_id, order_date, amount)
    VALUES (order_id, customer_id, order_date, CASE WHEN amount < 0 THEN 0 ELSE amount END)
WITH recent AS (
  SELECT order_id, customer_id, order_date, amount, status
  FROM ods.orders
  WHERE order_date >= DATE '2024-01-01'
)
SELECT order_id, customer_id, order_date, amount, status FROM recent;
