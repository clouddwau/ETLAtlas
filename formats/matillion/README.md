# Matillion Data Productivity Cloud / Maia (DPL)

Sources: the data pipeline language page (https://docs.maia.ai/docs/guides/data-pipeline-language), the SQL and SQL
Script component pages (https://docs.maia.ai/docs/components/sql, https://docs.maia.ai/docs/components/sql-script),
and Matillion's own sample pipelines (https://github.com/MatillionPartnerEngineering/DPCBestPracticePipelines).
The docs describe the structure; the component type ids and parameter keys below were read from the sample
`.orch.yaml` / `.tran.yaml` files, because the docs do not list YAML keys. `examples/` is an original, small
pipeline in the same shape.

## Object model
- **Orchestration pipeline** (`*.orch.yaml`, `type: "orchestration"`): control flow. Components are linked by
  `transitions` (`success`, `failure`, `unconditional`) and run in order.
- **Transformation pipeline** (`*.tran.yaml`, `type: "transformation"`): data flow. Components are linked by
  `sources` (the upstream component names) and run as one pushed-down query.
- **Component**: an entry in `pipeline.components`, a map keyed by component name. It has `type` (an id such as
  `sql-script`), `parameters` (always incl. `componentName`), and `sources` or `transitions`.
- **Project / Git**: pipelines are plain files in a Git repository, folders allowed; there is one YAML file per pipeline.
- Matillion ETL (legacy, on-premise) jobs are a different format and are not covered.

```yaml
type: "transformation"
version: "1.0"
pipeline:
  components:
    Read Orders:                 # key = component name
      type: "table-input"
      parameters: {componentName: "Read Orders", database: "[Environment Default]", schema: "raw", targetTable: "orders"}
    Sum By Customer:
      type: "sql"
      sources: ["Read Orders"]
      parameters: {componentName: "Sum By Customer", query: "SELECT ... FROM $T{Read Orders} ..."}
```

## Every place SQL, table and column references can live
| Place | Component type id | Locator id |
|---|---|---|
| SQL Script component (DDL/DML), `parameters.sqlScript` | `sql-script` | orch-sql-script |
| Query Result To Scalar / Grid, `parameters.query` | `query-to-scalar`, `query-to-grid` | orch-query-to-scalar, orch-query-to-grid |
| Run Transformation, `parameters.transformationJob` | `run-transformation` | orch-run-transformation |
| Run Orchestration, `parameters.orchestrationJob` | `run-orchestration` | orch-run-orchestration |
| Table Input table, `parameters.targetTable` (+ `database`, `schema`) | `table-input` | tran-table-input |
| SQL component SELECT, `parameters.query` | `sql` | tran-table-input-sql |
| Rewrite Table / Table Update target, `parameters.targetTable` | `rewrite-table`, `table-update` | tran-table-output |
| Aggregate `parameters.aggregations` ([column, function] pairs) | `aggregate` | tran-aggregate-expressions |
| Calculator `parameters.calculations` ([expression, output column] pairs) | `calculator` | tran-calculator-expressions |

`tran-table-input-sql` keeps the id it had when the locators were written for a guessed layout; Table Input has no
query option, the SELECT lives in the SQL component. Embedded fragments written as JSON Pointers work for any
component: `/pipeline/components/<component name>/parameters/<key>` (the name is the key, spaces allowed).

## `$T{...}` table references
A SQL component refers to upstream components as `$T{Component Name}`; Matillion substitutes the table or view the
upstream component produces at run time. The extractor handles it in two steps, in this order:
1. `bindings.yaml` `replace` entries apply first, so a case can pin any reference:
   ```yaml
   replace:
     "$T{Read Orders}": raw.orders
   ```
2. A remaining `$T{X}` is resolved from the same pipeline file when `X` is a Table Input, Rewrite Table or Table
   Update component: the result is `database.schema.targetTable`, leaving out `[Environment Default]` and empty
   parts. Any other upstream component (a SQL, Filter, Join ... component) produces an intermediate result with no
   table name, so its `$T{X}` stays in the text as a documented placeholder. Map it with a `replace` binding or let
   the lineage tool treat it as the upstream component's output.

No per-tool code reads `bindings.yaml`: `replace` is the shared mechanism, `$T{}` resolution is the built-in default
behind it. `etlatlas extract --tool matillion <dir>` returns the raw text (placeholders intact); resolution happens
for case fragments (`etlatlas extract --case ...`).

## Parameter and expression syntax
- `${name}` references pipeline variables (also project and environment variables); values depend on the run, so a
  parser must substitute them or mark the reference dynamic. Map them with `replace` bindings if a case needs them.
- `[Environment Default]` for `database`/`schema` means the environment's configured database/schema.
- Component SQL is in the warehouse dialect of the environment.

## Lineage pitfalls
- SQL Script components run SQL directly (DDL/DML) and bypass transformation pipelines.
- A pipeline reference (`transformationJob`, `orchestrationJob`) is a pipeline name or folder path, not a file path;
  resolve it within the project.
- `$T{X}` names a component, not a table; the table comes from that component's parameters.
- Variables and environment defaults make table names per-environment; static lineage is per environment.
- Component type ids and parameter keys come from sample files, not a published schema; unlisted types
  (e.g. `join`, `filter`, `rename`) carry column logic that these locators do not extract.

## Doc links
- DPL: https://docs.maia.ai/docs/guides/data-pipeline-language
- SQL component: https://docs.maia.ai/docs/components/sql
- SQL Script component: https://docs.maia.ai/docs/components/sql-script
- Samples: https://github.com/MatillionPartnerEngineering/DPCBestPracticePipelines
