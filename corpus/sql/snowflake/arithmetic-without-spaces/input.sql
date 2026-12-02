INSERT INTO dw.order_line_facts (order_id, line_index, quantity, price_milli, margin, discount_pct)
SELECT order_id, line_no-1, quantity, price*1E+3, price-cost-discount, (discount/price)*100
FROM stg.order_lines
WHERE quantity-1>=0;
