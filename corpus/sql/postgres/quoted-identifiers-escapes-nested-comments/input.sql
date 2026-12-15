-- feed load /* outer /* nested */ still inside the outer comment */
CREATE TABLE staging."Customer Feed" (
    "Customer ID" integer,
    "Full ""Legal"" Name" varchar(100),
    "Region" varchar(20)
);

INSERT INTO mart.customer_summary (customer_id, name, region)
SELECT "Customer ID",
       "Full ""Legal"" Name" || E' (it\'s fine)',
       coalesce("Region", $q$n/a$q$)
FROM staging."Customer Feed"
WHERE "Full ""Legal"" Name" <> $$don't load$$;
