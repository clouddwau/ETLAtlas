# Verifying cases against real engines

A case is **engine-verified** when a real database engine has run its SQL. `etlatlas verify` makes that a
repeatable command: it starts a published engine image in local Docker, runs the cases for that engine, reports
every failure, and with `--write` records the passing checks in `provenance.verified` of each `case.yaml`.
`etlatlas validate --require-trust` then counts those cases as trusted (the rule is `trust_status` in
`src/etlatlas/core.py`: a case needs an `execute`, `execute-seeded` or `lineage-trace` check).

An engine is ground truth and a parser is not, so verification never reads a parser's output. When a case fails,
the engine's error is the finding. Expectations are not edited to make a case pass: if an expectation is wrong on
the engine's evidence, fix it in its own pull request that quotes the engine output.

## Running it

You need Docker and the `verify` extra (`ruamel.yaml`, used only to write `case.yaml`):

```
uv sync --extra verify
uv run etlatlas verify --engine sqlserver                    # report only
uv run etlatlas verify --engine sqlserver --case sql/tsql/merge-scd1 --checks execute
uv run etlatlas verify --engine sqlserver --write            # also record the passing checks
```

To use a Docker engine other than the `docker` on your PATH, set `ETLATLAS_DOCKER` to the command that runs its
CLI. On Windows, for the engine inside a WSL distro instead of Docker Desktop:

```
$env:ETLATLAS_DOCKER = "wsl -d Ubuntu -- docker"
```

With a `wsl` command, file paths passed to `docker cp` are translated to `/mnt/<drive>/...` and the
throwaway password variable is forwarded through `WSLENV`. No Docker port is opened.

| Engine | Image | Cases | Needs |
| --- | --- | --- | --- |
| `sqlserver` | `mcr.microsoft.com/mssql/server:2022-latest` | `tsql`, `azure-sql` | about 2 GB RAM |
| `oracle` | `gvenzl/oracle-free:slim` | `oracle` | about 2 GB RAM |
| `spark` | `apache/spark:4.0.0` with `io.delta:delta-spark_2.13:4.0.0` | `databricks`, `spark` | downloads the Delta jars on first use |
| `postgres` | `postgres:17` | `postgres` | about 200 MB RAM |
| `mysql` | `mysql:8.4` | `mysql` | about 500 MB RAM |
| `trino` | `trinodb/trino:latest` (Iceberg connector, file metastore) | `trino` | about 2 GB RAM, 30 to 60 s start |

Only the published images are used. The harness starts a container named `etlatlas-verify-<engine>` with a random
throwaway password (it exists only in the container's environment and is never printed), and removes it when it
finishes. `--keep` leaves it running and reuses it on the next call, which saves the start-up time while you work
on one case.

Options: `--case ID` (repeatable, id prefixes work), `--checks NAME` (repeatable), `--write`, `--keep`, `--strict`.
The exit status is 1 when a check that `case.yaml` already records as passing now fails (a regression), or with
`--strict` when any check fails.

## The checks

| Check | What it proves |
| --- | --- |
| `parse` | The engine's parser accepts every batch (`SET PARSEONLY ON`). SQL Server only; `psql`, `mysql` and `trino` have no parse-only mode. |
| `compile` | The engine plans every statement against the case's catalog tables without running it (`SET NOEXEC ON`; `EXPLAIN PLAN FOR` on Oracle DML; `EXPLAIN` on Spark, PostgreSQL, MySQL and Trino: DML runs under EXPLAIN and every other statement runs for real, so a later `INSERT` finds the table an earlier `CREATE` made). Oracle cannot plan DDL or PL/SQL, so a case with no DML skips this check instead of passing it. |
| `execute` | The catalog tables are created empty with `export.ddl()` (types mapped to the engine's), then every statement from `split.yaml` runs in order. Statements that share a `batch` number run as one batch, and a case with no batch numbers is one batch, which is how T-SQL variables and temp tables behave. |
| `execute-seeded` | The same after inserting one plausible row into each table, so runtime errors (bad time-zone names, JSON paths) show up. |
| `lineage-trace` | Every source column gets a distinct marker value. After each statement the harness reads the target column of each `direct/identity` and `direct/transformation` edge in `expected.yaml` and checks that the source's marker arrived (the whole value for identity, contained in the value for a transformation). |

How `lineage-trace` stays honest:

- Edges that are not direct (aggregations, filters, joins, windows) are skipped and counted in the entry's `notes`.
- Tables that are only written get no seed row, and the target's own seeded value is ignored.
- If nothing reaches a target (a join key or a filter did not match the seed rows) the edge is *untraceable*, not
  failed. The harness retries those edges with `*_id` and `*_key` columns sharing one marker (so joins match) and
  `status` and `region` seeded plausibly (so filters match). Edges proven only that way are counted in `notes`.
- A target that holds rows but not the source's marker is a **failure**: the expectation says a column flows
  somewhere it does not.
- A case where no edge could be traced is reported as skipped, and `lineage-trace` is not recorded for it.

## What `--write` records

For each case with at least one trust-bearing check passing, one entry in `provenance.verified`, replacing the
entry for the same `engine` and leaving other engines' entries alone:

```yaml
verified:
  - engine: SQL Server
    version: 16.0.4325.4 (RTM-CU28, Developer Edition (64-bit))
    date: "2026-12-10"
    harness: etlatlas verify 0.2.0
    checks: [parse, compile, execute, execute-seeded, lineage-trace]
    notes: "lineage-trace: 3 direct column edges traced, 0 untraceable, 0 not direct/identity or direct/transformation skipped"
```

Only the checks that passed are listed. The file is edited with ruamel.yaml's round-trip mode, so key order,
comments and flow or block style are kept. `split.yaml`, `expected.yaml`, `lexical.yaml` and `embedded.yaml` are
never touched.

## When a case fails

Read the engine's message first. Three kinds of cause:

1. **The SQL is not valid on that engine.** For example `sql/oracle/insert-all-q-quote` reads `raw.orders`, and
   `RAW` is a reserved word in Oracle (`ORA-00903`). That is a finding about the case, not a harness bug. Record it,
   and leave the case unverified until the input is changed in its own pull request.
2. **The expectation is wrong.** The engine delivered a different column than `expected.yaml` says. Fix the
   expectation in a separate pull request that quotes the engine output.
3. **The catalog or seed is too thin** for the statement (a missing table, a filter nothing satisfies). Add the
   table to `corpus/_catalogs/` or make the case's seed rows satisfy it.

## Not covered

- Snowflake, Redshift, BigQuery, Teradata, Synapse and Fabric have no local Docker engine. Their cases are
  reviewed by hand (`provenance.reviewed`).
- ETL tool cases (SSIS, Informatica, Talend ...) embed SQL that depends on the tool's runtime. They are reviewed by hand.
- PostgreSQL, MySQL and Trino are checked on an empty database per run; a case that needs a unique key for `ON CONFLICT`
  or `ON DUPLICATE KEY` creates its own table, because catalog files carry no constraints.
- Spark runs Databricks SQL, not Databricks: Unity Catalog, `QUALIFY` and other Databricks-only syntax fail on
  Spark and are findings, not verified.

## In CI

`.github/workflows/verify.yml` runs weekly and on demand. It runs each engine with `--write` off, never commits,
and fails when a case that `case.yaml` records as verified no longer passes.
