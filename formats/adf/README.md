# Azure Data Factory (ADF) JSON formats

Tool registry entry: `registry/tools/adf.yaml`. Locators: `locators.yaml` in this folder.

## Object model

| Object | Role | References |
| --- | --- | --- |
| Pipeline | Orchestration unit | Activities; parameters; child pipelines via ExecutePipeline |
| Activity | Step inside a pipeline | Input/output datasets, linked service, nested activities (ForEach) |
| Dataset | Typed view of one data location | `linkedServiceName`; parameters passed by callers |
| LinkedService | Connection | Key Vault secret references; parameters |
| Trigger | Starts pipelines | `pipelines[].pipelineReference`; parameter values |
| DataFlow | Mapping data flow graph | Sources and sinks reference datasets by name |
| IntegrationRuntime, Factory | Compute and factory settings | Not SQL-bearing |

A pipeline refers to datasets by `referenceName`, and datasets refer to linked services the same way. Copy activities carry `inputs` and `outputs` (one dataset each) plus `typeProperties`. Lookup and Script activities name their linked service or dataset directly.

## On-disk layout (git integration)

```
<repo>/
  pipeline/<name>.json
  dataset/<name>.json
  linkedService/<name>.json
  dataflow/<name>.json
  trigger/<name>.json
  integrationRuntime/<name>.json
  factory/<factory-name>.json
```

Each file has `name` and `properties`. Folder placement in the authoring UI is stored in `properties.folder` and does not change the directory. The `examples/mini-project/` folder in this repo shows this layout.

## Where SQL and references live

| Location | Property path | Lineage meaning |
| --- | --- | --- |
| Copy source query | `typeProperties.source.sqlReaderQuery` | Read source (SQL text) |
| Copy sink pre-script | `typeProperties.sink.preCopyScript` | Target-side SQL before load |
| Copy column mapping | `typeProperties.translator.mappings[]` (`source.name` to `sink.name`) | Column lineage |
| Legacy column mapping | `typeProperties.translator.columnMappings` (object `{"a": "b"}` or string `a: b, c: d`) | Column lineage, older exports |
| Copy datasets | `inputs[]` / `outputs[]` `referenceName` | Table/file endpoints |
| Lookup query | `typeProperties.source.sqlReaderQuery` | Read, usually a watermark or control query |
| Lookup dataset | `typeProperties.dataset.referenceName` | Read of one table |
| Script activity | `typeProperties.scripts[].text` | Arbitrary SQL, can write and read |
| Stored procedure | `typeProperties.storedProcedureName` plus `storedProcedureParameters` | Call; body is in the database, not here |
| ForEach | `typeProperties.items.value`, nested `typeProperties.activities[]` | Repeats nested activities |
| ExecutePipeline | `typeProperties.pipeline.referenceName` | Continues lineage in the child pipeline |
| Data flow | `typeProperties.sources[]`, `sinks[]` `dataset.referenceName` | Endpoints; logic is in `scriptLines` and transformations |
| Dataset table | `typeProperties.schema`, `typeProperties.table` (string or expression) | Physical table name |
| Trigger parameters | `pipelines[].parameters.<name>.value` | Values feeding pipeline parameters |

## Parameter and expression syntax

- Expression objects: `{"value": "@pipeline().parameters.loadDate", "type": "Expression"}`. They appear as a whole property value, for example a stored procedure parameter, a ForEach `items`, or a dataset `table`.
- Interpolation inside strings: `"... '@{pipeline().parameters.loadDate}' ..."`. The text around the braces is plain SQL, so the expression must be resolved before the SQL can be parsed. Treat unresolved placeholders as opaque identifiers, not as real names.
- Common scopes: `pipeline().parameters.<n>`, `pipeline().Pipeline`, `item()` (inside ForEach, `@item().table`), `activity('<name>').output.<path>` (runtime value), `dataset().<n>`, `linkedService().<n>`, `trigger().scheduledTime`.
- Parameterized datasets and linked services pass names through `parameters` on the reference. A dataset's `schema`/`table` may therefore be unknown until the caller is read.

## Lineage pitfalls

- A `sqlReaderQuery` that interpolates `@{activity(...)...}` or `@{item()...}` cannot be parsed as-is. Record the query text, mark the expression parts, and resolve table names from dataset parameters where possible.
- Dataset tables are often expressions. Lineage needs the caller's parameter values, which come from the ForEach `items`, a parent pipeline, or a trigger.
- Copy `translator` can be missing: column lineage then falls back to name matching of source and sink columns.
- Copy can use `sqlReaderQuery` or a table from the dataset. Do not assume both are present.
- Script activity `scripts[]` can hold several batches with different `type` values (`Query` or `NonQuery`). Each is a separate SQL statement stream.
- ForEach bodies run once per item. A single locator may describe several runtime tables.
- The stored procedure body is not in the pipeline. Link through the procedure name and a catalog of procedures.
- Mapping data flow logic is Spark-based. Only source and sink dataset names are SQL-relevant here.
- Secrets are Key Vault references (`AzureKeyVaultSecret`). Never expect a plaintext connection string.
- Connection and datasets for the same logical table can differ in name. Resolve by dataset `typeProperties`, not by dataset name.

## Examples

`examples/mini-project/` (all names fictional):

- `pipeline/pl_copy_orders_demo.json`: Lookup (watermark), Script, Copy (`sqlReaderQuery`, `preCopyScript`, `mappings`), SqlServerStoredProcedure, ForEach with a nested Copy (legacy `columnMappings`) and ExecutePipeline.
- `pipeline/pl_child_audit.json`: child pipeline with a Script activity.
- `dataset/DsAzureSqlTable.json`, `dataset/DsAzureSqlDWTable.json`: parameterized `schema` and `table`.
- `linkedService/LsAzureSqlDatabase.json` (AzureSqlDatabase, parameterized database), `LsAzureSqlDW.json` (AzureSqlDW, Key Vault secret), `LsAzureBlobFS.json` (AzureBlobFS, Key Vault secret), `LsKeyVault.json`.
- `dataflow/df_orders_clean.json`: mapping data flow with dataset source and sink.
- `trigger/tr_daily.json`: schedule trigger passing `loadDate`.

Schemas for the lineage-relevant subset: `schema/pipeline.schema.json`, `schema/dataset.schema.json`, `schema/linkedService.schema.json`. Properties not listed stay allowed.

## Documentation

- Introduction: https://learn.microsoft.com/azure/data-factory/introduction
- Copy activity: https://learn.microsoft.com/azure/data-factory/copy-activity-overview
- Schema and type mapping: https://learn.microsoft.com/azure/data-factory/copy-activity-schema-and-type-mapping
- Lookup, Script, stored procedure, ForEach, ExecutePipeline: https://learn.microsoft.com/azure/data-factory/control-activity-lookup , https://learn.microsoft.com/azure/data-factory/transform-data-using-script , https://learn.microsoft.com/azure/data-factory/transform-data-using-stored-procedure , https://learn.microsoft.com/azure/data-factory/control-activity-foreach
- Expression language: https://learn.microsoft.com/azure/data-factory/control-flow-expression-language-functions
- Parameterized linked services and datasets: https://learn.microsoft.com/azure/data-factory/parameterize-linked-services
- Git integration: https://learn.microsoft.com/azure/data-factory/source-control

Checked 2026-12-10 against Microsoft Learn:

- `translator.mappings` (TabularTranslator) is the current model and what the authoring UI writes. The legacy `columnMappings` is still supported, as an object or as the `a: b, c: d` string, and relies on `structure` sections in the datasets: https://learn.microsoft.com/azure/data-factory/copy-activity-schema-and-type-mapping
- The Script activity `type` is `Script`; each `scripts[]` entry has `type` `Query` (the default) or `NonQuery` and the SQL in `text`: https://learn.microsoft.com/azure/data-factory/transform-data-using-script
