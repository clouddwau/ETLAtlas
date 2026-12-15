CREATE EXTERNAL DATA SOURCE remote_sales
WITH (TYPE = RDBMS, LOCATION = 'sales-srv.database.windows.net', DATABASE_NAME = 'SalesDb', CREDENTIAL = remote_cred);
CREATE EXTERNAL TABLE dbo.remote_orders (order_id int, customer_id int, order_date date, amount decimal(18,2), status varchar(10))
WITH (DATA_SOURCE = remote_sales, SCHEMA_NAME = 'dbo', OBJECT_NAME = 'orders');
INSERT INTO stg.orders (order_id, customer_id, order_date, amount, status)
SELECT order_id, customer_id, order_date, amount, status
FROM dbo.remote_orders
WHERE status = 'closed';
