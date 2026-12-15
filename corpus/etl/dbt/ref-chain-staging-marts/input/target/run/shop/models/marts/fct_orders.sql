
  
    

  create  table "etlatlas_chk"."analytics"."fct_orders__dbt_tmp"
  
  
    as
  
  (
    select
    o.order_id,
    o.customer_id,
    c.customer_name,
    c.region,
    o.order_date,
    o.amount
from "etlatlas_chk"."analytics"."stg_orders" as o
join "etlatlas_chk"."analytics"."stg_customers" as c
    on c.customer_id = o.customer_id
  );
  