select payment_id, amount_usd from analytics.payments_usd order by payment_id;
select customer_id, placed_amount, shipped_amount from analytics.order_status_amounts order by customer_id;
