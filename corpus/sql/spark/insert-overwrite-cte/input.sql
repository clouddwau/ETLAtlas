INSERT OVERWRITE TABLE mart.daily_sales
WITH live AS (
    SELECT order_id, customer_id, order_date, amount
    FROM sales.orders
    WHERE status <> 'cancelled'
)
SELECT l.order_date, c.region, SUM(l.amount), COUNT(*)
FROM live l
JOIN sales.customers c ON c.customer_id = l.customer_id
GROUP BY l.order_date, c.region;
