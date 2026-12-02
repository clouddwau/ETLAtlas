INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT o.order_id, o.customer_id, o.order_date, o.amount * v.sign_factor
FROM stg.orders AS o
JOIN (VALUES ('shipped', 1), ('returned', -1)) AS v (status, sign_factor)
  ON v.status = o.status
