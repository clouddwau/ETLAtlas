CREATE EXTERNAL DATA SOURCE curated
WITH (LOCATION = 'https://contoso.dfs.core.windows.net/lake/curated')
GO
CREATE EXTERNAL FILE FORMAT parquet_ff WITH (FORMAT_TYPE = PARQUET)
GO
CREATE EXTERNAL TABLE dbo.daily_sales_ext
WITH (LOCATION = 'daily_sales/', DATA_SOURCE = curated, FILE_FORMAT = parquet_ff)
AS
SELECT v.order_year, SUM(v.amount) AS total_amount
FROM dbo.v_orders_raw AS v
GROUP BY v.order_year
