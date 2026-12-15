
  create view "etlatlas_chk"."analytics"."stg_orders__dbt_tmp"
    
    
  as (
    select
    order_id,
    customer_id,
    order_date,
    amount
from "etlatlas_chk"."raw"."orders"
where status <> 'cancelled'
  );