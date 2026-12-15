CREATE OR REPLACE PROCEDURE dw.load_fact_sales(run_date DATE)
RETURNS VARCHAR
LANGUAGE SQL
AS
$$
BEGIN
  DELETE FROM dw.fact_sales WHERE order_date = :run_date;
  INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
  SELECT o.order_id, d.customer_key, o.order_date, o.amount
  FROM stg.orders o
  JOIN dw.dim_customer d ON d.customer_id = o.customer_id AND d.is_current = TRUE
  WHERE o.order_date = :run_date;
  RETURN 'ok';
END;
$$;
CALL dw.load_fact_sales('2024-06-30'::DATE);
