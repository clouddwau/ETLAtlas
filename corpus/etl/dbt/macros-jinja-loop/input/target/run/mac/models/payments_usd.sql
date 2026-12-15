
  create view "etlatlas_chk"."analytics"."payments_usd__dbt_tmp"
    
    
  as (
    select
    payment_id,
    order_id,
    method,
    
    round(amount_cents / 100.0, 2)
 as amount_usd
from "etlatlas_chk"."raw"."payments"
  );