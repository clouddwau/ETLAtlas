select
    customer_id,
    customer_name,
    sum(amount) as total_amount,
    count(order_id) as order_count
from "etlatlas_chk"."analytics"."fct_orders"
group by customer_id, customer_name
