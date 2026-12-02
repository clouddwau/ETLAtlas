INSERT INTO dw.order_snapshot (snapshot_date, source_system, order_id, year, month, day, amount)
SELECT CURRENT_DATE AS snapshot_date,
       'web' source_system,
       order_id,
       DATE_PART(year, order_date) AS year,
       EXTRACT(month FROM order_date) month,
       DAY(order_date) AS day,
       amount
FROM stg.orders;
