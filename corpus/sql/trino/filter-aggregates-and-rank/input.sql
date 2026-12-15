INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
SELECT order_date, region, total_amount, order_count
FROM (
    SELECT o.order_date, c.region,
           sum(o.amount) FILTER (WHERE o.status = 'shipped') AS total_amount,
           CAST(count(*) FILTER (WHERE o.status = 'shipped') AS integer) AS order_count,
           rank() OVER (PARTITION BY c.region ORDER BY sum(o.amount) DESC) AS rnk
    FROM sales.orders o
    JOIN sales.customers c ON c.customer_id = o.customer_id
    GROUP BY o.order_date, c.region
) ranked
WHERE rnk <= 5;
