SELECT [o].[customer_id], SUM([o].[amount]) AS [total]
INTO #cust_totals
FROM [dbo].[orders] AS [o]
GROUP BY [o].[customer_id]
GO
INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
SELECT CAST(GETDATE() AS date), c.region, SUM(t.total), COUNT(*)
FROM #cust_totals t
JOIN dbo.customers c ON c.customer_id = t.customer_id
GROUP BY c.region
GO
DROP TABLE #cust_totals
