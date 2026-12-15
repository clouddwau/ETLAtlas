select
    customer_id,
    customer_name,
    sum(amount) as total_amount,
    count(order_id) as order_count
from {{ ref('fct_orders') }}
group by customer_id, customer_name
