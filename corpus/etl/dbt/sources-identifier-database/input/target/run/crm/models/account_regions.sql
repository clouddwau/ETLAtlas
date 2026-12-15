
  
    

  create  table "etlatlas_chk"."analytics"."account_regions__dbt_tmp"
  
  
    as
  
  (
    

select
    a.account_id,
    a.account_name,
    r.region_name
from "etlatlas_chk"."analytics"."stg_accounts" as a
join "etlatlas_chk"."raw"."crm_regions_v2" as r
    on r.region_code = a.region_code
  );
  