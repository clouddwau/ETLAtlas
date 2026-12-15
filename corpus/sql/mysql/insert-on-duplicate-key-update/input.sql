CREATE TABLE mart.customer_totals (
    customer_id INT NOT NULL PRIMARY KEY,
    total_amount DECIMAL(18,2) NOT NULL,
    order_count INT NOT NULL,
    last_order_date DATE
);

INSERT INTO mart.customer_totals (customer_id, total_amount, order_count, last_order_date)
SELECT customer_id, SUM(amount), COUNT(*), MAX(order_date)
FROM sales.orders
GROUP BY customer_id
ON DUPLICATE KEY UPDATE
    total_amount = total_amount + VALUES(total_amount),
    order_count = order_count + VALUES(order_count),
    last_order_date = GREATEST(last_order_date, VALUES(last_order_date));
