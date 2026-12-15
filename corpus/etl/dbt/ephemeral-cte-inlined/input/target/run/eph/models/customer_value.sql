
  
    

  create  table "etlatlas_chk"."analytics"."customer_value__dbt_tmp"
  
  
    as
  
  (
    

with __dbt__cte__int_order_totals as (


select
    customer_id,
    sum(amount) as lifetime_amount,
    count(order_id) as order_count
from "etlatlas_chk"."raw"."orders"
where status = 'shipped'
group by customer_id
) select
    c.customer_id,
    c.name,
    t.lifetime_amount,
    t.order_count
from "etlatlas_chk"."raw"."customers" as c
left join __dbt__cte__int_order_totals as t
    on t.customer_id = c.customer_id
  );
  