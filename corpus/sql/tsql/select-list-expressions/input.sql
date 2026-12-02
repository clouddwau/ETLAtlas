INSERT INTO dw.rep_region (rep_id, rep_name, role, region)
SELECT rep_id, name, role, region
FROM stg.sales_reps
WHERE role <> 'inactive'
INSERT INTO dw.order_line_margin (order_id, line_no, line_total, margin, abs_margin)
SELECT ol.order_id, ol.line_no,
       ROUND(ol.price * ol.quantity, 2),
       (ol.price - ol.cost) * ol.quantity,
       ABS((ol.price - ol.cost - ol.discount) * ol.quantity)
FROM stg.order_lines AS ol
