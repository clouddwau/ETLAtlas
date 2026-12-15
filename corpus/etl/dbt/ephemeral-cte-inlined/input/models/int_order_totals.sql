{{ config(materialized='ephemeral') }}

select
    customer_id,
    sum(amount) as lifetime_amount,
    count(order_id) as order_count
from {{ source('shop', 'orders') }}
where status = 'shipped'
group by customer_id
