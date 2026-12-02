DECLARE
  v_cnt NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM stg.orders;
  IF v_cnt > 0 THEN
    EXECUTE IMMEDIATE 'TRUNCATE TABLE dw.daily_sales';
    INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
    SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
    FROM stg.orders o JOIN dw.dim_customer c ON c.customer_id = o.customer_id
    GROUP BY o.order_date, c.region;
  END IF;
  COMMIT;
END;
/
