CREATE SET VOLATILE TABLE vt_latest (
  customer_id INTEGER,
  name VARCHAR(100),
  region VARCHAR(20)
) PRIMARY INDEX (customer_id)
ON COMMIT PRESERVE ROWS;
INSERT INTO vt_latest (customer_id, name, region)
SELECT customer_id, name, region FROM stg.customers;
UPDATE d FROM dw.dim_customer d, vt_latest v
SET name = v.name, region = v.region
WHERE d.customer_id = v.customer_id;
