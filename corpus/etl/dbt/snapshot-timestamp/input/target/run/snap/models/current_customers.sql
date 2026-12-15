
  create view "etlatlas_chk"."analytics"."current_customers__dbt_tmp"
    
    
  as (
    select
    customer_id,
    name,
    region
from "etlatlas_chk"."analytics"."customers_snapshot"
where dbt_valid_to is null
  );