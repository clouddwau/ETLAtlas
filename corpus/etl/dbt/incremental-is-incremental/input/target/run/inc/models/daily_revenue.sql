
  
    

  create  table "etlatlas_chk"."analytics"."daily_revenue__dbt_tmp"
  
  
    as
  
  (
    

select
    order_date,
    sum(amount) as revenue,
    count(order_id) as order_count
from "etlatlas_chk"."analytics"."orders_incremental"
group by order_date
  );
  