CREATE VIEW dbo.v_orders_raw AS
SELECT r.filepath(1) AS order_year, r.order_id, r.customer_id, r.amount
FROM OPENROWSET(
    BULK 'https://contoso.dfs.core.windows.net/lake/raw/orders/year=*/*.parquet',
    FORMAT = 'PARQUET'
) AS r;
