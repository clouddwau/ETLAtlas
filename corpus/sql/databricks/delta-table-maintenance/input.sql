CREATE TABLE IF NOT EXISTS dw.fact_sales_delta (
  order_id INT,
  customer_key INT,
  order_date DATE,
  amount DECIMAL(18,2)
) USING DELTA
PARTITIONED BY (order_date);
INSERT INTO dw.fact_sales_delta
SELECT order_id, customer_key, order_date, amount FROM dw.fact_sales;
CREATE OR REPLACE TABLE dw.fact_sales_snapshot DEEP CLONE dw.fact_sales_delta;
CREATE TABLE IF NOT EXISTS dw.fact_sales_dev SHALLOW CLONE dw.fact_sales_delta;
OPTIMIZE dw.fact_sales_delta WHERE order_date >= '2024-01-01' ZORDER BY (customer_key);
MSCK REPAIR TABLE raw.orders_ext;
