CREATE EXTERNAL DATA SOURCE remote_crm
WITH (TYPE = RDBMS, LOCATION = 'crm-srv.database.windows.net', DATABASE_NAME = 'CrmDb', CREDENTIAL = remote_cred);
CREATE EXTERNAL TABLE dbo.remote_customers (customer_id int, region varchar(20))
WITH (DATA_SOURCE = remote_crm, SCHEMA_NAME = 'crm', OBJECT_NAME = 'accounts');
INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
SELECT o.order_date, rc.region, SUM(o.amount), COUNT(*)
FROM dbo.orders AS o
JOIN dbo.remote_customers AS rc ON rc.customer_id = o.customer_id
GROUP BY o.order_date, rc.region;
