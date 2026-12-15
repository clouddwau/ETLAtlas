INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
WITH RECURSIVE days (d) AS (
    SELECT DATE '2024-01-01'
    UNION ALL
    SELECT d + INTERVAL 1 DAY FROM days WHERE d < DATE '2024-01-31'
)
SELECT days.d, 'ALL', COALESCE(SUM(o.amount), 0), COUNT(o.order_id)
FROM days
LEFT JOIN sales.orders o ON o.order_date = days.d
GROUP BY days.d;
