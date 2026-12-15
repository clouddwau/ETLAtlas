CREATE VIEW dw.v_daily_sales AS
SELECT order_date, region, total_amount FROM dw.daily_sales
GO
GRANT SELECT ON dw.v_daily_sales TO public
REVOKE SELECT ON dw.daily_sales FROM public
