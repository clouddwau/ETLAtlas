{{ config(materialized='table') }}

select
    c.customer_id,
    c.name,
    t.lifetime_amount,
    t.order_count
from {{ source('shop', 'customers') }} as c
left join {{ ref('int_order_totals') }} as t
    on t.customer_id = c.customer_id
