{{ config(materialized='view') }}

select
    customer_id,
    order_count
from {{ ref('int_order_totals') }}
where order_count >= 2
