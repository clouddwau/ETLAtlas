CREATE OR REPLACE VIEW `dw`.`v_current_customer` AS
SELECT `customer_id`, `name`, `region`
FROM `stg`.`customers`
QUALIFY ROW_NUMBER() OVER (PARTITION BY `customer_id` ORDER BY `updated_at` DESC) = 1;
