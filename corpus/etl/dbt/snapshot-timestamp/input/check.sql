select customer_id, region, dbt_valid_to is null from analytics.customers_snapshot where customer_id = 1 order by dbt_valid_from;
select count(*) from analytics.current_customers;
