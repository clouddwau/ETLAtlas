CREATE OR REPLACE SYNONYM stg.src_orders FOR ods.orders;
CREATE OR REPLACE SYNONYM dw.sales FOR dw.fact_sales;
INSERT INTO dw.sales (order_id, customer_key, order_date, amount)
SELECT order_id, customer_id, order_date, amount FROM stg.src_orders;
