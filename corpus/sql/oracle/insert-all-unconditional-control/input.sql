TRUNCATE TABLE etl.control;
INSERT ALL
  INTO dw.dim_customer (customer_key, customer_id, name, region, valid_from, is_current)
  VALUES (customer_id, customer_id, name, region, run_date, 1)
  INTO etl.control (table_name, enabled)
  VALUES (name, 1)
SELECT customer_id, name, region, TRUNC(SYSDATE) AS run_date
FROM stg.customers
WHERE updated_at >= TRUNC(SYSDATE) - 1;
COMMIT;
