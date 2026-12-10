INSERT INTO dw.dim_customer (customer_key, customer_id, name, region, valid_from, is_current)
SELECT customer_id, customer_id, name, region, CAST(updated_at AS date), 1
FROM stg.customers
WHERE name ~ '^[A-Za-z]'
  AND name !~ '[Tt]est'
  AND region !~ '^X'
  AND region ~ '^[A-Z]{2}$';
