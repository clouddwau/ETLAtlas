CREATE EXTERNAL TABLE dbo.orders_by_file
WITH (LOCATION = 'orders_by_file/', DATA_SOURCE = curated, FILE_FORMAT = parquet_ff)
AS
SELECT r.filepath(1) AS order_year, r.filename() AS source_file, r.order_id, r.amount
FROM OPENROWSET(
    BULK 'https://contoso.dfs.core.windows.net/lake/raw/orders/year=*/*.parquet',
    FORMAT = 'PARQUET'
) AS r
WHERE r.filepath(1) = '2024';
