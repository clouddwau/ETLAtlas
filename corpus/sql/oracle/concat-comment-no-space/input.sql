INSERT INTO dw.dim_customer (customer_key, customer_id, name, region, valid_from, is_current)
SELECT c.customer_id, c.customer_id,
       c.name ||-- append the region; reports show this label
       ' (' || c.region || ')',
       c.region, TRUNC(SYSDATE), 1
FROM stg.customers c;
UPDATE etl.control SET enabled = 0 WHERE table_name = 'dim_customer';
COMMIT;
