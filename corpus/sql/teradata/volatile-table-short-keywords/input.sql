CREATE VOLATILE TABLE vt_orders AS (
  SEL order_id, customer_id, order_date, amount
  FROM stg.orders
  QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY order_date DESC) = 1
) WITH DATA ON COMMIT PRESERVE ROWS;
INS INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SEL v.order_id, d.customer_key, v.order_date, v.amount
FROM vt_orders v
JOIN dw.dim_customer d ON d.customer_id = v.customer_id;
