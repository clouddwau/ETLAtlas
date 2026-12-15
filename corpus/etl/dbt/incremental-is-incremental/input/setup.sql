-- Source tables that dbt reads; created once, outside dbt, as a loader would. Run as: psql -d etlatlas_chk -f setup.sql
DROP SCHEMA IF EXISTS raw CASCADE;
DROP SCHEMA IF EXISTS analytics CASCADE;
CREATE SCHEMA raw;
CREATE TABLE raw.customers (customer_id int, name text, region text, updated_at timestamp);
CREATE TABLE raw.orders (order_id int, customer_id int, order_date date, amount numeric(18,2), status text, updated_at timestamp);
CREATE TABLE raw.payments (payment_id int, order_id int, method text, amount_cents int, created_at timestamp);
CREATE TABLE raw.crm_regions_v2 (region_code text, region_name text);
INSERT INTO raw.customers VALUES
  (1, 'Ada', 'emea', '2024-01-01 09:00'), (2, 'Bo', 'apac', '2024-01-01 09:00'), (3, 'Cy', 'amer', '2024-01-02 09:00');
INSERT INTO raw.orders VALUES
  (10, 1, '2024-01-03', 120.50, 'shipped', '2024-01-03 10:00'),
  (11, 1, '2024-01-04', 80.00, 'placed', '2024-01-04 10:00'),
  (12, 2, '2024-01-04', 45.25, 'cancelled', '2024-01-04 11:00'),
  (13, 3, '2024-01-05', 300.00, 'shipped', '2024-01-05 12:00');
INSERT INTO raw.orders VALUES (20, 1, '2024-01-07', 60.00, 'shipped', '2024-01-07 10:00');
INSERT INTO raw.payments VALUES (100, 10, 'card', 12050, '2024-01-03 10:05'), (101, 13, 'wire', 30000, '2024-01-05 12:05');
INSERT INTO raw.crm_regions_v2 VALUES ('EMEA', 'Europe, Middle East and Africa'), ('APAC', 'Asia Pacific'), ('AMER', 'Americas');
