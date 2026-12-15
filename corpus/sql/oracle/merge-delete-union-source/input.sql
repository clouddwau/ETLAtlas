MERGE INTO dw.fact_sales f
USING (
  SELECT order_id, customer_id, order_date, amount FROM stg.orders
  UNION ALL
  SELECT order_id, customer_id, order_date, amount FROM ods.orders
) s
ON (f.order_id = s.order_id)
WHEN MATCHED THEN
  UPDATE SET f.amount = s.amount, f.order_date = s.order_date
  DELETE WHERE (f.amount = 0)
WHEN NOT MATCHED THEN
  INSERT (order_id, customer_key, order_date, amount)
  VALUES (s.order_id, s.customer_id, s.order_date, s.amount);
