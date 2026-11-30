SELECT order_id, customer_id, order_date, amount FROM dbo.orders WHERE status <> 'void'
