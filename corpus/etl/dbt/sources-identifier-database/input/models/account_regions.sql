{{ config(materialized='table') }}

select
    a.account_id,
    a.account_name,
    r.region_name
from {{ ref('stg_accounts') }} as a
join {{ source('crm', 'regions') }} as r
    on r.region_code = a.region_code
