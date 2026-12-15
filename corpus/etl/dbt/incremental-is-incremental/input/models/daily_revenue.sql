{{ config(materialized='table') }}

select
    order_date,
    sum(amount) as revenue,
    count(order_id) as order_count
from {{ ref('orders_incremental') }}
group by order_date
