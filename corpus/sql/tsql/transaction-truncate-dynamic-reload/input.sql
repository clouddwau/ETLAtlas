BEGIN TRANSACTION
TRUNCATE TABLE dw.daily_sales
DECLARE @sql nvarchar(max) =
    N'INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count) ' +
    N'SELECT o.order_date, c.region, SUM(o.amount), COUNT(*) ' +
    N'FROM dbo.orders AS o JOIN dbo.customers AS c ON c.customer_id = o.customer_id ' +
    N'WHERE o.order_date >= @since GROUP BY o.order_date, c.region'
EXEC sp_executesql @sql, N'@since date', @since = '2024-01-01'
UPDATE dw.fact_sales SET amount = s.amount
FROM dw.fact_sales AS f JOIN stg.orders AS s ON s.order_id = f.order_id
COMMIT TRANSACTION
