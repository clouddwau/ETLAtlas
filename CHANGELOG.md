# Changelog

ETLAtlas follows the rules in [docs/versioning.md](docs/versioning.md). Each entry lists added cases and every
corrected expectation, so a change in a parser's score can be traced to the parser or to the corpus.

## Unreleased

Added:
- Spark SQL and Trino dialects with 17 cases (8 and 9), verified on Spark 4.0 with Delta and on Trino with the Iceberg
  connector (`execute`, `execute-seeded`, `lineage-trace` where traceable). Catalogs `corpus/_catalogs/{spark,trino}.yaml`;
  three Databricks cases are now tagged `spark-using-format`. The Spark engine creates every catalog schema, runs
  non-DML statements for real under `compile`, and `lineage-trace` retries a failed edge with aligned keys.
- `ETLATLAS_DOCKER` picks the Docker CLI `etlatlas verify` runs, e.g. `wsl -d Ubuntu -- docker` for the engine
  inside a WSL distro instead of Docker Desktop (see docs/verifying.md).

Changed:
- Registry accuracy pass on the remaining "Unverified" notes (2026-12-15). Resolved against vendor docs: Databricks has no
  double-quoted identifiers (Identifiers page: backticks only); BTEQ IF condition operands (Teradata Testing Status
  Values topic); the stale IDMC note now reflects the real-export rework. Reworded as open or no-public-source, with the
  sources checked: Synapse dedicated SELECT INTO (Microsoft docs still contradict each other), Synapse serverless
  system procedures, Synapse sqlscript wrapper, DataStage `.dsx`, Talend `.item`, PowerCenter `powrmart.dtd`. No
  expectation changed.

Added:
- PostgreSQL and MySQL dialects with 18 cases (10 and 8), each verified on PostgreSQL 17 / MySQL 8.4 with `execute`,
  `execute-seeded` and `lineage-trace` where traceable. New features (`sql-open-source.yaml`), statement type
  `replace_into`, catalogs `corpus/_catalogs/{postgres,mysql}.yaml`; registry entries for Spark SQL and Trino
  (cases follow). `databricks` no longer lists Spark SQL as an alias.
- `etlatlas verify --engine postgres|mysql|trino`: PostgreSQL 17, MySQL 8.4 and Trino (Iceberg connector on a file
  metastore) in local Docker, with `compile` (EXPLAIN on DML), `execute`, `execute-seeded` and `lineage-trace`. The
  Spark engine now also runs the `spark` dialect. The weekly verify workflow runs the new engines.
- Depth pass over the nine ETL tools: 16 new cases (second case per tool, a third for SSIS, Talend, Matillion, DataStage,
  PowerCenter and the data flow tool), new tables in `corpus/_catalogs/depth-etl.yaml`. 76 of the 87 ETL features that had
  fewer than 2 cases now have at least 2. All new cases are AI-reviewed; each note states what could not be checked
  (for example XML spellings known only from real exports, and Informatica docs that returned 403).
  Still thin: datastage-isx-xml-export, -shared-container, -command-activity, -nextgen-flow-zip,
  informatica-stored-procedure-transformation, -parameter-file-override, -export-package-dependencies,
  pc-instance-overrides, pc-mapplet-reuse, pc-sql-transformation, matillion-branch-per-pipeline (no public real export or
  readable doc to evidence the layout).
- Extractor: `dfs_transformations` skips a leading `parameters{...}` block in data flow scripts; PowerCenter locators for
  update strategy, source filter, owner/prefix overrides, parameter filename and mapplet instances.
- Re-tagged existing cases where a feature was genuinely present (`talend-subjob-triggers`, `matillion-sql-component`,
  `informatica-connection-reference`).
- Oracle, Teradata and BTEQ depth: 23 new cases (16 Oracle, 6 Teradata, 1 BTEQ) lifting oracle-merge-delete, oracle-insert-all, oracle-execute-immediate, oracle-package, oracle-connect-by, oracle-synonym, oracle-database-link, oracle-q-quote-literal, teradata-volatile-table, teradata-set-multiset-table, bteq-dot-commands and teradata-fastload-mload to two or more cases, plus recursive-cte, cte, merge, update, truncate-table and mixed-join-syntax. New catalog `corpus/_catalogs/depth-oracle-td.yaml`; statement types `create_package` and `create_synonym` added. Teradata and database-link cases are AI-reviewed against the docs pages named in each case; the others are engine-verified on Oracle.
- 22 T-SQL family depth cases (new catalog `corpus/_catalogs/depth-tsql.yaml`): 12 engine-verified on SQL Server
  (`tsql/select-into-cte-union`, `merge-output-audit`, `transaction-truncate-dynamic-reload`, `view-grant-revoke`,
  `string-agg-within-group`, `mixed-join-comma-after-join`, `openjson-default-schema`;
  `azure-sql/grant-revoke-schema-load`, `percentile-within-group`, `mixed-join-values-select-into`,
  `at-time-zone-shipments`, `string-line-continuation-load-log`) and 10 AI-reviewed against Microsoft Learn
  (Synapse dedicated/serverless external tables, CTAS options, filepath()/filename(), Fabric FROM-first and
  GROUP BY ALL, Azure SQL elastic query external tables, BULK INSERT from Blob Storage).
- Ten cloud-warehouse depth cases (Snowflake 3, Redshift 3, BigQuery 2, Databricks 2) on the new catalog
  `corpus/_catalogs/depth-cloud.yaml`, all AI-reviewed against vendor docs: COPY INTO with `$n` transformation and
  FLATTEN, `EXECUTE IMMEDIATE $$` blocks and `$$` procedures, recursive CTEs, Redshift temp-table COPY/MERGE/UPDATE,
  Spectrum INSERT, UNLOAD, materialized views, SUPER paths, BigQuery scripting with EXECUTE IMMEDIATE, wildcard
  UNNEST and ARRAY_AGG(STRUCT), Databricks time travel, INSERT OVERWRITE DIRECTORY, OPTIMIZE and
  materialized-view REFRESH. Every `sql-cloud-dw` feature now has at least two cases.
- Three benchmark runners, each in its own subprocess so its dependencies stay apart: `sqlfluff` (L1 split and
  statement types, L2 token classes; no lineage), `openlineage-sql` (L3 tables, L4 columns; no Oracle or Teradata
  dialect) and `datahub` (DataHub's `create_lineage_sql_parsed_result` with an in-memory schema resolver, L3/L4;
  install `acryl-datahub[sql-parser]` into its own environment and set `ETLATLAS_DATAHUB_PYTHON`). Optional
  extras `sqlfluff`, `openlineage` and `datahub`; the weekly bench installs and runs all three. Registry
  `parser_dialects` gain `openlineage-sql` and `datahub` names; dialects a parser lacks are skipped.
- `etlatlas coverage --min-cases N` lists features with fewer than N cases, grouped by dialect or ETL tool (features
  with neither go under `common`); `--fail` exits 1 when any are listed, for CI.
- AI review of `etl/informatica-powercenter/sq-override-lookup-pre-sql` against powrmart.dtd and real POWERMART
  exports (input layout confirmed; SQL attribute values now use `&apos;` as real exports do, TASKINSTANCE gets the
  DTD-required `REUSABLE`). Expectations unchanged.
- `etl/informatica-idmc/mapping-overrides-pre-post-sql` input rewritten from a guessed flat JSON to the shape of a
  real IICS export package (`Explore/<project>/<name>.DTEMPLATE`, `bin/@3.json` = `content.transformations` with
  `advancedProperties` Pre SQL / Post SQL and `dataAdapter.object.customQuery`), then AI-reviewed with the gaps
  stated in its note. Fragments, expected.yaml and bindings unchanged.
- Informatica IDMC locators, README, schema and example rewritten to the layout of a real IICS export package
  (`bin/@3` JSON: `content.transformations[]`, `advancedProperties` Pre SQL / Post SQL,
  `dataAdapter.object.customQuery`, transformation-level `links`). Stored procedure and parameter default locators
  dropped (no evidence). No expectation changed.
- Extraction: a data flow script option locator for ADF mapping data flows. `script_option: {transformation, option}`
  in `formats/<tool>/locators.yaml` reads a string (or array of strings) option such as `query`, `preSQLs` or
  `postSQLs` out of the script (`scriptLines` or `script`), honouring backslash escapes and `{expression}` parts of
  double-quoted strings. Embedded fragments address it as `<JSON Pointer>#<stream>.<option>[<n>]`, for example
  `/properties/typeProperties/scriptLines#sales.query`. New locators `dataflow-source-query`,
  `dataflow-sink-pre-sql`, `dataflow-sink-post-sql`.
- Extraction: Matillion `$T{Component}` references resolve to the table of a Table Input, Rewrite Table or Table
  Update component in the same pipeline; others stay a placeholder that `bindings.yaml` `replace` maps (bindings win).
- Matillion locators and README rewritten to the documented data pipeline language (`pipeline.components` map,
  `sql-script`, `sql`, `run-transformation`, `run-orchestration`, `table-input`, `rewrite-table`, ...). No
  expectation changed; `formats/matillion/examples` now matches the DPL shape.
- `provenance.ai_reviewed` and an `ai-reviewed` trust level: an independent AI review against vendor documentation
  (`reviewer`, `date`, `sources`, optional `notes`). It counts for `validate --require-trust`, ranks below
  engine-verified and maintainer-reviewed, and is labelled separately on the site. Recorded with
  `etlatlas review --ai-approve --case ... --reviewer ... --source URL [--note ...]`.
- `etlatlas review`: an interactive terminal tool for the maintainer to review cases by hand. It shows a case's
  input, expected split, token checks, table lineage and column edges, and approves (writes `reviewed`,
  `reviewed_by`, `reviewed_on` into `case.yaml`), flags (note in `out/review-flags.md` plus a ready `gh issue create`
  command) or skips. `--list` prints the queue; `--case`, `--dialect`, `--tool`, `--all` and `--reviewer` select cases
  and the name. See [docs/reviewing.md](docs/reviewing.md).
- Case schema (v1, additive): `provenance.verified` (engine runs: `engine`, `version`, `date`, `harness`, `checks`,
  optional `notes`), `provenance.reviewed_by` and `provenance.reviewed_on`, the last two required when `reviewed: true`.
- `etlatlas validate --require-trust` errors on every case that is neither engine-verified nor reviewed. The rule is
  one function, `etlatlas.core.trust_status`, shared with the site.
- The 18 T-SQL and Azure SQL cases carry a `verified` entry from the SQL Server 2022 CU28 run recorded in commit
  `65e7bb4` (parse, compile, execute, execute-seeded). No expectation changed.
- `etlatlas verify --engine sqlserver|oracle|spark [--case ID] [--checks ...] [--write]`: runs cases on real engines
  in local Docker (SQL Server 2022, Oracle Database Free, Apache Spark with Delta Lake) and records the passing
  `parse`, `compile`, `execute`, `execute-seeded` and `lineage-trace` checks in `provenance.verified` with the engine's
  version and the harness version. See [docs/verifying.md](docs/verifying.md). Optional extra: `verify` (ruamel.yaml,
  used only to write `case.yaml`).
- `.github/workflows/verify.yml`: weekly, read-only; fails when a case recorded as verified stops passing.

Changed:
- `etl/datastage/dsx-connector-sql`: input rewritten to the layout seen in public `.dsx` files (connector properties in an 
  `XMLProperties` XML value with CDATA elements, `StageType` names the connector, Transformer `Derivation` lines in output 
  column sub-records) and AI-reviewed. The AfterSQL fragment and its `after` process are removed, because no public export 
  shows that element. Other expectations are unchanged.

## 0.2.0 (2026-12-10): public beta

First release on PyPI (`pip install etlatlas`). The corpus content is unchanged from 0.1.0. Every case is still
`reviewed: false`: engine verification and maintainer review are the work toward 1.0 (see the
[review queue](https://clouddwau.github.io/ETLAtlas/review.html)).

Added:
- `etlatlas site`: a static website with the scoreboard, coverage, a case browser (input, expected split and
  lineage, and each runner's result with what it missed) and the review queue. It is published to
  <https://clouddwau.github.io/ETLAtlas/>.
- Bench results record, per case, the statements, tables and column edges each runner missed or added.
- `corpus_sha256` in the JSON bundle, the profiles export and bench results, and `etlatlas --version`, so results
  can cite the exact corpus they used.
- A CI check that a pull request does not change corpus expectations and scoring code together.
- Docs: [adding a runner](docs/adding-a-runner.md), [using the JSON bundle](docs/using-the-bundle.md),
  [versioning](docs/versioning.md); issue templates for new cases, wrong expectations and new parsers.

Changed:
- `etlatlas bench` and `etlatlas coverage` work from an installed wheel. They write to the current directory
  instead of the package's data folder.
- Releases build and test the wheel, then wait for a maintainer to approve the PyPI upload.
- The `sqlparser` runners now score the clouddwau fork's 0.7.0 release.

## 0.1.0 (2026-11-30)

Not released to PyPI.
- Schemas v1, the registry, and the validate, export, extract, coverage and bench tooling.
- 72 cases:
  - 12 SQL dialects: T-SQL, Azure SQL, Synapse dedicated and serverless, Fabric Warehouse, Snowflake,
    Databricks, BigQuery, Redshift, Teradata and BTEQ, and Oracle.
  - 9 ETL formats: Azure Data Factory, ADF Mapping Data Flow, Synapse pipelines, SSIS, Informatica PowerCenter
    and IDMC, Talend, DataStage and Matillion.
- Runners: sqlparse, sqlparse with dialect profiles, sqlparser, sqllineage, sqllineage on sqlparse and on
  sqlparser, FlowScope and sqlglot.
- `etlatlas survey` for unlabelled SQL, and exports for sqllineage, FlowScope, sqlparse and OpenLineage, plus the
  JSON bundle and dialect profiles.
