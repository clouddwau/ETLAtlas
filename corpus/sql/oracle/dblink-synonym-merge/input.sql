CREATE OR REPLACE SYNONYM stg.remote_customers FOR stg.customers@crm_link;
MERGE INTO dw.dim_customer d
USING (SELECT customer_id, name, region FROM stg.remote_customers) c
ON (d.customer_id = c.customer_id)
WHEN MATCHED THEN
  UPDATE SET d.name = c.name, d.region = c.region
WHEN NOT MATCHED THEN
  INSERT (customer_key, customer_id, name, region, valid_from, is_current)
  VALUES (c.customer_id, c.customer_id, c.name, c.region, TRUNC(SYSDATE), 1);
