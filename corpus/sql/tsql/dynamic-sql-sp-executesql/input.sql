DECLARE @schema sysname = N'stg'
DECLARE @sql nvarchar(max) =
    N'INSERT INTO ' + QUOTENAME(@schema) + N'.orders (order_id, amount) ' +
    N'SELECT order_id, amount FROM dbo.orders WHERE order_date >= @since'
EXEC sp_executesql @sql, N'@since date', @since = '2024-01-01'
