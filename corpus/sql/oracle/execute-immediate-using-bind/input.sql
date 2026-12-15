DECLARE
  v_sql    VARCHAR2(400);
  v_cutoff DATE := DATE '2024-01-01';
BEGIN
  v_sql := 'INSERT INTO stg.orders_closed (order_id, customer_id, order_date, amount) '
        || 'SELECT order_id, customer_id, order_date, amount FROM ods.orders WHERE order_date >= :cutoff';
  EXECUTE IMMEDIATE v_sql USING v_cutoff;
  COMMIT;
END;
/
