CREATE EXTERNAL DATA SOURCE lake_raw
WITH (LOCATION = 'abfss://raw@contoso.dfs.core.windows.net', TYPE = HADOOP);
CREATE EXTERNAL FILE FORMAT parquet_ff WITH (FORMAT_TYPE = PARQUET);
CREATE EXTERNAL TABLE dbo.orders_ext (order_id int, customer_id int, order_date date, amount decimal(18,2))
WITH (LOCATION = '/orders/', DATA_SOURCE = lake_raw, FILE_FORMAT = parquet_ff);
CREATE TABLE stg.orders_copy
WITH (DISTRIBUTION = ROUND_ROBIN, HEAP)
AS
SELECT order_id, customer_id, order_date, amount
FROM dbo.orders_ext;
