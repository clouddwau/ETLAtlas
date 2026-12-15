INSERT INTO dw.order_summary (order_id, products, total_quantity)
SELECT order_id,
       STRING_AGG(product_name, ',') WITHIN GROUP (ORDER BY product_name),
       SUM(quantity)
FROM stg.order_lines
GROUP BY order_id
