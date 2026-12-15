
  create view "etlatlas_chk"."analytics"."stg_accounts__dbt_tmp"
    
    
  as (
    select
    customer_id as account_id,
    name as account_name,
    upper(region) as region_code
from "etlatlas_chk"."raw"."customers"
  );