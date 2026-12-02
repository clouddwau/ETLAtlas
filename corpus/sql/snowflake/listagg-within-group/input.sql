INSERT INTO dw.order_summary (order_id, products, total_quantity)
SELECT order_id,
       LISTAGG(DISTINCT product_name, ', ') WITHIN GROUP (ORDER BY product_name) AS products,
       SUM(quantity) AS total_quantity
FROM stg.order_lines
GROUP BY order_id;
