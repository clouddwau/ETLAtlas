select
    customer_id,
    name as customer_name,
    upper(region) as region
from {{ source('shop', 'customers') }}
