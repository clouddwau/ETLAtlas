select
    customer_id as account_id,
    name as account_name,
    upper(region) as region_code
from {{ source('crm', 'accounts') }}
