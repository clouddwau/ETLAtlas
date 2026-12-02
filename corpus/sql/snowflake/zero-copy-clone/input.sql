CREATE OR REPLACE TABLE dw.fact_sales_backup CLONE dw.fact_sales;
CREATE TABLE stg.orders_before_load CLONE stg.orders
  AT (OFFSET => -3600);
INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT order_id, customer_id, order_date, amount
FROM stg.orders_before_load;
