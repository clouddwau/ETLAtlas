CREATE MULTISET VOLATILE TABLE vt_day AS (
  SELECT order_id, customer_id, order_date, amount
  FROM stg.orders
  WHERE order_date = CURRENT_DATE
) WITH DATA ON COMMIT PRESERVE ROWS;
MERGE INTO dw.fact_sales AS f
USING vt_day AS s
ON f.order_id = s.order_id
WHEN MATCHED THEN UPDATE SET amount = s.amount, order_date = s.order_date
WHEN NOT MATCHED THEN INSERT (order_id, customer_key, order_date, amount)
  VALUES (s.order_id, s.customer_id, s.order_date, s.amount);
