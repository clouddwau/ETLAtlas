select
    customer_id,
    name,
    region
from {{ ref('customers_snapshot') }}
where dbt_valid_to is null
