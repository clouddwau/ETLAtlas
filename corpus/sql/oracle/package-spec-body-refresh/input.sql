CREATE OR REPLACE PACKAGE dw.load_pkg AS
  PROCEDURE refresh_daily_sales;
END load_pkg;
/
CREATE OR REPLACE PACKAGE BODY dw.load_pkg AS
  PROCEDURE refresh_daily_sales IS
  BEGIN
    EXECUTE IMMEDIATE 'TRUNCATE TABLE dw.daily_sales';
    INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
    SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
    FROM stg.orders o
    JOIN dw.dim_customer c ON c.customer_id = o.customer_id
    GROUP BY o.order_date, c.region;
    COMMIT;
  END refresh_daily_sales;
END load_pkg;
/
BEGIN
  dw.load_pkg.refresh_daily_sales;
END;
/
