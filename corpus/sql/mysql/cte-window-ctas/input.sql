CREATE TABLE mart.latest_orders AS
WITH ranked AS (
    SELECT order_id, customer_id, order_date, amount,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date DESC, order_id DESC) AS recency_rank
    FROM sales.orders
)
SELECT order_id, customer_id, order_date, amount, recency_rank
FROM ranked
WHERE recency_rank <= 3;

INSERT INTO mart.customer_summary (customer_id, lifetime_amount, last_order_date)
SELECT customer_id, SUM(amount), MAX(order_date)
FROM mart.latest_orders
GROUP BY customer_id;
