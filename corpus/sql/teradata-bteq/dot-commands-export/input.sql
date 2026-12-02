.RUN FILE = /etc/etl/logon.bteq
.SET ERROROUT STDOUT
DELETE FROM stg.orders ALL;
.IF ERRORCODE <> 0 THEN .QUIT 8
INSERT INTO stg.orders
SEL order_id, customer_id, order_date, amount, status FROM raw.orders
WHERE order_date >= DATE '2024-01-01';
.IF ERRORCODE <> 0 THEN .QUIT 8
.EXPORT REPORT FILE = /data/out/daily_sales.txt
SEL order_date, SUM(amount) FROM dw.fact_sales GROUP BY 1;
.EXPORT RESET
.LOGOFF
.QUIT 0
