CREATE OR REPLACE PROCEDURE dw.load_daily_sales(run_date DATE)
BEGIN
  IF (SELECT COUNT(*) FROM stg.orders WHERE order_date = run_date) > 0 THEN
    DELETE FROM dw.daily_sales WHERE order_date = run_date;
    INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
    SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
    FROM stg.orders AS o
    JOIN stg.customers AS c ON c.customer_id = o.customer_id
    WHERE o.order_date = run_date
    GROUP BY o.order_date, c.region;
  END  IF;
  IF (SELECT COUNT(*) FROM dw.daily_sales WHERE order_date = run_date) = 0 THEN
    RAISE USING MESSAGE = 'no rows loaded';
  END
  IF;
END;
CALL dw.load_daily_sales(CURRENT_DATE());
INSERT INTO etl.control (table_name, enabled) VALUES ('daily_sales', TRUE);
