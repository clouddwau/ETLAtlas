.LOGON tdpid/etl_user,etl_password
.IMPORT DATA FILE = /data/in/orders.dat
.REPEAT RECS 200 PACK 100
USING (order_id INTEGER, customer_id INTEGER, order_date DATE, amount DECIMAL(18,2), status CHAR(10))
INSERT INTO stg.orders (order_id, customer_id, order_date, amount, status)
VALUES (:order_id, :customer_id, :order_date, :amount, :status);
.IF ERRORCODE <> 0 THEN .GOTO fail
BEGIN TRANSACTION;
INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT o.order_id, d.customer_key, o.order_date, o.amount
FROM stg.orders o JOIN dw.dim_customer d ON d.customer_id = o.customer_id;
END TRANSACTION;
.LOGOFF
.QUIT 0
.LABEL fail
.QUIT 8
