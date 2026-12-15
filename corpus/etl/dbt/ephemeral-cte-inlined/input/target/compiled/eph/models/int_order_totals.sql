

select
    customer_id,
    sum(amount) as lifetime_amount,
    count(order_id) as order_count
from "etlatlas_chk"."raw"."orders"
where status = 'shipped'
group by customer_id