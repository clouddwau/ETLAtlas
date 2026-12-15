CREATE EXTERNAL DATA SOURCE raw_lake
WITH (LOCATION = 'https://contoso.dfs.core.windows.net/lake/raw');
CREATE EXTERNAL FILE FORMAT parquet_ff WITH (FORMAT_TYPE = PARQUET);
CREATE EXTERNAL TABLE dbo.customers_ext (customer_id int, name varchar(100), region varchar(20))
WITH (LOCATION = 'customers/', DATA_SOURCE = raw_lake, FILE_FORMAT = parquet_ff);
GO
CREATE VIEW dbo.v_customer_files AS
SELECT r.filename() AS source_file, r.customer_id, r.name
FROM OPENROWSET(BULK 'customers/*.parquet', DATA_SOURCE = 'raw_lake', FORMAT = 'PARQUET') AS r;
