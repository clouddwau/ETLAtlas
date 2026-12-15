SELECT c.customer_id, c.name, r.region_label
INTO #customer_labels
FROM dbo.customers c
JOIN (VALUES ('EMEA'), ('APAC')) AS m(region) ON m.region = c.region, dbo.regions r
WHERE r.region = c.region
