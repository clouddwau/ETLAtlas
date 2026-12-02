# Matillion Data Productivity Cloud (DPC)

Status: the Git file structure of `.orch.yaml` and `.tran.yaml` is NOT verified. Official Git overview and Git
integration pages were the only sources reached (the fetch returned redirects, so content was not read). The
examples in `examples/` are original guesses in the shape the locators expect and must be checked against a real
Git export before the locators are trusted.

## Object model
- **Project**: maps to one Git repository; holds pipelines and environment variables.
- **Branch**: pipelines are assigned to Git branches; the docs recommend non-main branches for development.
- **Orchestration pipeline** (`*.orch.yaml`): control flow. Components run in sequence: SQL script, stored procedure,
  transformation call and others.
- **Transformation pipeline** (`*.tran.yaml`): data flow. Components are table input, transform (aggregate and
  others) and table output.
- **Environment variables**: values resolved per target environment.

An orchestration references a transformation by pipeline name; the transformation's tables are resolved through
connections and environment variables.

## On-disk / export layout
- Git-backed: one file per pipeline, `.orch.yaml` for orchestration and `.tran.yaml` for transformation.
- Deployment through Git sync or the Matillion GitHub Action (which uploads these files as artifacts).
- Matillion ETL (legacy, on-premise) jobs are a different format that DPC does not read from Git. Not covered here.

## Every place SQL, table and column references can live
| Place | Locator id |
|---|---|
| Orchestration SQL script component | orch-sql-script |
| Orchestration stored procedure call | orch-stored-procedure |
| Orchestration call to a transformation pipeline | orch-run-transformation |
| Table input table name | tran-table-input |
| Table input SQL override | tran-table-input-sql |
| Table output table name | tran-table-output |
| Table output column mappings | tran-output-column-mapping |
| Aggregate expressions | tran-aggregate-expressions |

## Parameter and expression syntax
- Environment variables are referenced inside names and SQL, shown as `${name}` in Matillion UI text. Our examples
  avoid them; a parser must substitute values per environment or mark the reference dynamic.
- Aggregate and component expressions are SQL fragments in the warehouse dialect of the connection.

## Lineage pitfalls
- Orchestration SQL script components execute SQL directly and bypass transformation pipelines.
- A transformation pipeline reference is a pipeline name, not a path; resolve it within the project.
- Column mappings name source and target columns; computed columns come from expressions, not from mappings.
- Environment variables can change schema and table names per environment, so static lineage is per environment only.

## Doc links
- Git overview: https://docs.matillion.com/data-productivity-cloud/designer/docs/git-overview
- Git integration: https://docs.matillion.com/data-productivity-cloud/security/docs/git-integration
