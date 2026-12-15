CREATE OR REPLACE VIEW stg.open_orders AS
SELECT order_id, customer_id, order_date, amount
FROM ods.orders
WHERE status = 'open';
CREATE OR REPLACE SYNONYM stg.current_orders FOR stg.open_orders;
INSERT INTO stg.orders_open (order_id, customer_id, order_date, amount)
SELECT order_id, customer_id, order_date, amount FROM stg.current_orders;
