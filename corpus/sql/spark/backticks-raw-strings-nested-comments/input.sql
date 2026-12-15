/* load /* nested */ still inside the outer bracketed comment */
-- line comment
INSERT INTO `mart`.`customer_summary` (`customer_id`, `name`, `region`)
SELECT c.`customer_id`,
       concat(c.`name`, "\t", 'O\'Neil', r'\d+'),
       coalesce(c.`region`, 'n/a')
FROM `sales`.`customers` c
WHERE c.`email` NOT LIKE '%\_test@%' AND c.`name` <> "say \"hi\"";
