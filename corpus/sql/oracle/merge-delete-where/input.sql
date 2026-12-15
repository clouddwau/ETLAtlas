MERGE INTO dw.dim_customer d
USING stg.customers c
ON (d.customer_id = c.customer_id)
WHEN MATCHED THEN
  UPDATE SET d.name = c.name, d.region = c.region
  DELETE WHERE (d.region = 'CLOSED')
WHEN NOT MATCHED THEN
  INSERT (customer_key, customer_id, name, region, valid_from, is_current)
  VALUES (c.customer_id, c.customer_id, c.name, c.region, TRUNC(SYSDATE), 1);
