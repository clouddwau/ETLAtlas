CREATE TABLE mart.orders_by_month
WITH (format = 'PARQUET')
AS
WITH monthly AS (
    SELECT date_trunc('month', order_date) AS order_month, customer_id, sum(amount) AS total_amount
    FROM sales.orders
    GROUP BY 1, 2
)
SELECT order_month, customer_id, total_amount
FROM monthly
WHERE total_amount > 0;

INSERT INTO mart.daily_sales (order_date, total_amount)
SELECT order_month, total_amount
FROM mart.orders_by_month;
