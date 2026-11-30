CREATE OR REPLACE STAGE raw.orders_stage
  URL = 's3://contoso-lake/raw/orders/'
  STORAGE_INTEGRATION = lake_int
  FILE_FORMAT = (TYPE = JSON);
COPY INTO raw.events_json (v)
FROM @raw.orders_stage/2024/
PATTERN = '.*[.]json'
ON_ERROR = 'CONTINUE';
