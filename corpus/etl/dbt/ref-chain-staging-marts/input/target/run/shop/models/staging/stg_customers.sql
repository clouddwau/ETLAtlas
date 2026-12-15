
  create view "etlatlas_chk"."analytics"."stg_customers__dbt_tmp"
    
    
  as (
    select
    customer_id,
    name as customer_name,
    upper(region) as region
from "etlatlas_chk"."raw"."customers"
  );