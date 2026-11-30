SELECT c.customer_id, c.name
FROM OPENROWSET(
    BULK 'https://contoso.dfs.core.windows.net/lake/raw/customers.csv',
    FORMAT = 'CSV', PARSER_VERSION = '2.0', HEADER_ROW = TRUE
) WITH (customer_id int, name varchar(100)) AS c;
