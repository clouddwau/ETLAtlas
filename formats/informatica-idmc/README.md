# Informatica IDMC (IICS Data Integration)

Status: the on-disk layout and the mapping JSON shape are NOT verified against an exported file. Sources:
the export REST reference and UI asset-export guide (see links below) and search summaries. Everything marked
"unverified" must be checked against a real package before the locators are trusted. Rechecked 2026-12-10:
docs.informatica.com refused automated fetches and searches found no public page describing the package
layout, so nothing here moved from unverified to verified.

## Object model
- **Project folder / organization**: assets live in folders inside one org.
- **Mapping**: graph of transformations plus `links` (port-to-port connections) and `parameters`.
- **Transformation**: Source, Target, Lookup, Expression, Aggregator, StoredProcedure and others. Each has a `type` and `properties`.
- **Connection**: named object; transformations reference it by name, not by value.
- **Mapping task**: runtime wrapper that runs a mapping with overrides. Taskflows chain tasks.
- **Parameter**: `$$NAME` values set by parameter file, task or default.

References: transformations point at connections by name, tables by `tableName`, and columns through `links`.

## On-disk / export layout
- Assets are exported with `POST /public/core/v3/export`, polled with GET, then downloaded from the `/package` endpoint as a ZIP.
- Reported (unverified): one JSON document per asset plus a metadata file, and a CSV listing the objects.
- Reported (unverified): mapping names get a type suffix inside the package (`.DTEMPLATE`) that is removed on import.
- `includeDependencies` defaults to true; schedules are not exported.
- Our `examples/export/m_order_totals.DTEMPLATE.json` is an original shape guess, not vendor output.

## Every place SQL, table and column references can live
| Place | Locator id |
|---|---|
| Source SQL override | source-sql-query |
| Source table name | source-table |
| Source connection | source-connection |
| Lookup SQL override | lookup-sql |
| Expression output fields | expression-fields |
| Aggregator output fields | aggregator-fields |
| Target table | target-table |
| Target pre-SQL | target-pre-sql |
| Target post-SQL | target-post-sql |
| Stored procedure name | stored-procedure-call |
| Port links (column lineage) | field-links |
| Parameter default values | parameter-default |

## Parameter and expression syntax
- `$$PARAM` tokens appear inside SQL strings and expressions. A lineage parser must substitute defaults or mark the reference dynamic.
- Expression fields use the Informatica expression language (function calls such as SUM, IIF), not SQL. Treat them as expressions, not SQL statements.
- Parameter file or task overrides can change table names at run time, so static lineage is a best-effort guess.

## Lineage pitfalls
- Column lineage needs the `links` graph; expression text alone does not say which port feeds which target.
- Pre-SQL and post-SQL run outside the data path; they can delete or update tables without any link.
- Source override SQL bypasses the port list, so the output columns come from the SQL, not from the source definition.
- Lookup SQL reads a second source that does not appear in the main link chain.
- Export limits: UI guide says 800 objects per file, REST reference says 1000.

## Doc links
- Export REST reference: https://onlinehelp.informatica.com/IICS/prod/CDI/en/tt-cloud-rest-api/Exporting_objects.html
- Asset export guide: https://onlinehelp.informatica.com/IICS/prod/dq/en/eq-cloud-asset-management/Asset_export.html
- Asset migration: https://onlinehelp.informatica.com/IICS/prod/CDI/en/vv-ingest-cloud-tasks/Asset_migration.html
