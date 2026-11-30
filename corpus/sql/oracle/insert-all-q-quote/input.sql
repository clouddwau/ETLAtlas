INSERT ALL
  WHEN status = 'closed' THEN
    INTO dw.fact_sales (order_id, customer_key, order_date, amount)
    VALUES (order_id, customer_id, order_date, amount)
  ELSE
    INTO stg.orders (order_id, customer_id, order_date, amount, status)
    VALUES (order_id, customer_id, order_date, amount, q'[re-open'd]')
SELECT order_id, customer_id, order_date, amount, status FROM raw.orders;
