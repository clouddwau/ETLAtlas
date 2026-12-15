

select
    order_id,
    customer_id,
    order_date,
    amount,
    updated_at
from "etlatlas_chk"."raw"."orders"

where updated_at > (select max(updated_at) from "etlatlas_chk"."analytics"."orders_incremental")
