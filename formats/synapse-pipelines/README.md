# Azure Synapse pipelines

Tool registry entry: `registry/tools/synapse-pipelines.yaml`. Locators: `locators.yaml` in this folder.

This format is a close relative of ADF. Read `formats/adf/README.md` first for the pipeline, activity, dataset, linked service and expression model. This file lists only what differs or what Synapse adds.

## Same as ADF

- Pipeline JSON: `name`, `properties.activities[]`, `dependsOn`, `parameters`.
- Activities: Copy (`sqlReaderQuery`, `sink.preCopyScript`, `translator.mappings` or legacy `columnMappings`), Lookup, Script (`scripts[].text`), ForEach (`items.value`, nested `activities`), ExecutePipeline.
- Datasets: parameterized `schema` and `table`, referenced by `referenceName`.
- Data flow: source and sink dataset references under `sources[]` and `sinks[]`.
- Expression syntax: `{"value": "...", "type": "Expression"}` objects and `@{...}` interpolation in strings.
- Secret handling through Key Vault references.

The lineage rules, pitfalls and locator approach are therefore the same. Use the ADF locators as the base and add the Synapse-only entries below.

## Differences

| Topic | ADF | Synapse workspace |
| --- | --- | --- |
| Storage | Git repo with `pipeline/`, `dataset/`, `linkedService/`, `dataflow/`, `trigger/` | Same folders plus `sqlscript/`, `notebook/`, `sparkjobdefinition/`, `bigDataPool/`, `sqlPool/` |
| SQL scripts | Not an artifact type; SQL lives in activities or in the database | `sqlscript/<name>.json` with `properties.content.query` and `currentConnection` (database, pool) |
| Stored procedure activity | `SqlServerStoredProcedure` against Azure SQL or SQL DW | `SqlPoolStoredProcedure` against a dedicated SQL pool, referenced by a top-level `sqlPool` property |
| Execution target | Linked service to a database or warehouse | SQL pool (dedicated or serverless) selected through a linked service and `currentConnection` |
| Notebooks | Not present | `notebook/` JSON with cells; activities call notebooks. Only SQL issued through Spark is relevant to lineage |
| Triggers | Same types | Same types, plus workspace-level event triggers |

Connector type names differ in places: Synapse examples use `SqlDWSource` and `SqlDWSink` for dedicated pools; ADF examples use `AzureSqlSource` for Azure SQL databases. Check the `type` of each source and sink before reading its query.

## Layout

```
<workspace-repo>/
  pipeline/<name>.json
  dataset/<name>.json
  linkedService/<name>.json
  dataflow/<name>.json
  trigger/<name>.json
  sqlscript/<name>.json
  notebook/<name>.json
  sparkjobdefinition/<name>.json
  integrationRuntime/<name>.json
```

Published workspace output (the ARM template branch) puts the same definitions in a different structure. Lineage analysis should use the authored JSON.

## SQL and reference locations

| Location | Property path | Notes |
| --- | --- | --- |
| SQL script | `properties.content.query` | Standalone SQL, bound to `currentConnection.databaseName` and `poolName` |
| Copy source query | `typeProperties.source.sqlReaderQuery` | Same as ADF |
| Copy sink pre-script | `typeProperties.sink.preCopyScript` | Same as ADF |
| Column mappings | `typeProperties.translator.mappings[]` or `columnMappings` | Same as ADF |
| Lookup query or dataset | `typeProperties.source.sqlReaderQuery`, `typeProperties.dataset` | Same as ADF |
| Script activity | `typeProperties.scripts[].text` | Same as ADF |
| Stored procedure | `typeProperties.storedProcedureName` plus parameters | Dedicated pool procedure body lives in the database |
| ForEach and ExecutePipeline | `typeProperties.items.value`, `typeProperties.activities[]`, `typeProperties.pipeline.referenceName` | Same as ADF |
| Data flow endpoints | `sources[]`, `sinks[]` `dataset.referenceName` | Same as ADF |

Scripts are the main Synapse-specific lineage source. Pipelines can call them indirectly (through activities that run the same SQL) or users can run them from Synapse Studio. Treat each `sqlscript` artifact as its own lineage unit with its own database context.

## Example

`examples/workspace/` (all names fictional):

- `sqlscript/sales_daily_load.json`: an `INSERT ... SELECT` with grouping against a dedicated pool, with `currentConnection` set.
- `pipeline/pl_sales_load.json`: Lookup, Script, Copy (query, pre-script, mappings), SqlPoolStoredProcedure, ForEach with a nested Copy and ExecutePipeline.
- `dataset/DsSynapseSqlTable.json`: parameterized dataset of type `SqlDWTable`.
- `dataflow/df_sales_clean.json`: mapping data flow with dataset source and sink.

The child pipeline `pl_sales_child_log` referenced by the ExecutePipeline activity is not part of the example.

## Pitfalls

- A script artifact and a pipeline can run the same SQL. Deduplicate by query text plus database, not by artifact name.
- `currentConnection` names the target database and pool. Without it, unqualified table names cannot be resolved.
- Serverless and dedicated SQL pools accept different SQL. Check the pool type before assuming T-SQL features such as `CTAS` or `COPY INTO`.
- Notebook cells can contain SQL through Spark. Those statements are outside this format's SQL locators and need a separate Spark SQL parse.
- Activity type names in Synapse can differ from ADF for the same operation. Check the activity `type` before applying an ADF locator.

## Documentation

- Synapse pipelines: https://learn.microsoft.com/azure/synapse-analytics/get-started-pipelines
- Workspace source control and artifact layout: https://learn.microsoft.com/azure/synapse-analytics/cicd
- SQL scripts: https://learn.microsoft.com/azure/synapse-analytics/sql/develop-sql-scripts
- Shared model (ADF): see `formats/adf/README.md` and its documentation links.

The `SqlPoolStoredProcedure` type name was confirmed on 2026-12-10: https://learn.microsoft.com/azure/synapse-analytics/data-integration/sql-pool-stored-procedure-activity

No source found for whether Synapse exports always use the `sqlscript` wrapper shown in the example. No Microsoft Learn page found documents the sqlscript artifact JSON.
