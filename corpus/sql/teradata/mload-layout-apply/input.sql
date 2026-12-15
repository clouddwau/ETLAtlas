.LOGTABLE dw.fact_sales_log;
.LOGON tdpid/etl_user,etl_password;
.BEGIN IMPORT MLOAD TABLES dw.fact_sales CHECKPOINT 0;
.LAYOUT sales_layout;
.FIELD order_id * INTEGER;
.FIELD customer_key * INTEGER;
.FIELD amount * DECIMAL(18,2);
.DML LABEL ins_sales;
INSERT INTO dw.fact_sales (order_id, customer_key, amount)
VALUES (:order_id, :customer_key, :amount);
.IMPORT INFILE "/data/in/sales.dat"
  LAYOUT sales_layout
  APPLY ins_sales;
.END MLOAD;
.LOGOFF;
