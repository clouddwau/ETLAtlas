select order_id, amount from analytics.orders_incremental where order_id in (11, 14) order by order_id;
select count(*) from analytics.orders_incremental;
