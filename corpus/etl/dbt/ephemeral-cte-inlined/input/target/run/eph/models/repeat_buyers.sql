
  create view "etlatlas_chk"."analytics"."repeat_buyers__dbt_tmp"
    
    
  as (
    

with __dbt__cte__int_order_totals as (


select
    customer_id,
    sum(amount) as lifetime_amount,
    count(order_id) as order_count
from "etlatlas_chk"."raw"."orders"
where status = 'shipped'
group by customer_id
) select
    customer_id,
    order_count
from __dbt__cte__int_order_totals
where order_count >= 2
  );