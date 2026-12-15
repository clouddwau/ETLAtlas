select
    customer_id,
    name,
    region
from "etlatlas_chk"."analytics"."customers_snapshot"
where dbt_valid_to is null
