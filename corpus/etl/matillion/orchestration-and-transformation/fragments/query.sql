SELECT customer_id, SUM(amount) AS total_amount FROM raw.orders WHERE status = 'OPEN' GROUP BY customer_id
