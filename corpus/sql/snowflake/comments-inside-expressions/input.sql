INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT o.order_id,
       d.customer_key,
       o.order_date,
       o.amount /* gross, before refunds */ AS amount
FROM stg.orders AS o
JOIN dw.dim_customer AS d
  ON d.customer_id = /* natural key */ o.customer_id
WHERE o.amount > /* minimum order */ 0
  AND o.status = -- only settled orders
      'settled';
