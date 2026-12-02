CREATE OR REPLACE PROCEDURE dw.load_dim_customer AS
  v_rows NUMBER := 0;
  CURSOR c_new IS
    SELECT customer_id, name, region FROM stg.customers;
BEGIN
  FOR r IN c_new LOOP
    INSERT INTO dw.dim_customer (customer_key, customer_id, name, region, valid_from, is_current)
    VALUES (r.customer_id, r.customer_id, r.name, r.region, TRUNC(SYSDATE), 1);
    v_rows := v_rows + 1;
  END LOOP;
  COMMIT;
END load_dim_customer;
/
BEGIN
  dw.load_dim_customer;
END;
/
