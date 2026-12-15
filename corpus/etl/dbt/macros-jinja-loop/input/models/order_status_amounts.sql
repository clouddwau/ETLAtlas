{{ config(materialized='table') }}

select
    customer_id,
    {{ amount_by_status(['placed', 'shipped']) }}
from {{ source('shop', 'orders') }}
group by customer_id
