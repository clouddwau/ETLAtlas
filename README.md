# ETLAtlas

The Atlas of ETL Languages and Syntax: a test corpus and set of schemas for **proprietary SQL dialects**
(Synapse serverless, Fabric Warehouse, Snowflake, Teradata BTEQ, ...) and **ETL definition formats**
(Azure Data Factory JSON, SSIS `.dtsx`, Informatica PowerCenter XML, ...). It is built to test and benchmark
lineage parsers such as [sqllineage](https://github.com/reata/sqllineage),
[FlowScope](https://github.com/pondpilot/flowscope), [sqlparse](https://github.com/andialbrecht/sqlparse) and
[sqlglot](https://github.com/tobymao/sqlglot),
without favouring any of them.

Each **case** holds an input (a SQL script or an exported ETL artifact), the schema context it needs, and expected
results in layers. Each tool is scored only on the layers it supports:

| Layer | What is checked | sqlparse | sqllineage | FlowScope | sqlglot |
|---|---|---|---|---|---|
| L0 | parses without error | ✓ | ✓ | ✓ | ✓ |
| L1 | statement split + statement type (`split.yaml`) | ✓ | – | ✓ | ✓ |
| L2 | token spot-checks (`lexical.yaml`) | ✓ | – | – | ✓ |
| L3 | table lineage (`expected.yaml`) | – | ✓ | ✓ | ✓ |
| L4 | column lineage (`expected.yaml`) | – | ✓ | ✓ | ✓ |

## Layout

```
schemas/v1/        JSON Schemas: the versioned contract for every file below
registry/          dialects/ (lexical profile + parser dialect names), tools/, features/, statement-types.yaml
formats/<tool>/    how each ETL format is structured: README.md, locators.yaml, examples/, schema/
corpus/sql/<dialect>/<case>/   case.yaml  input.sql  split.yaml  expected.yaml  [lexical.yaml]
corpus/etl/<tool>/<case>/      case.yaml  input/  embedded.yaml  bindings.yaml  expected.yaml
src/etlatlas/      Python tooling (validate, export, extract, bench)
bench/             runners and results; docs/scoreboard.md is generated from them
docs/              case-format.md, authoring-guide.md, coverage.md (generated)
```

## Use it

```sh
uv sync
uv run etlatlas validate                       # schemas, cross-references, spans, secrets
uv run etlatlas list --dialect synapse-serverless
uv run etlatlas export --target sqllineage --out out/   # also: flowscope, sqlparse, openlineage, bundle, profiles
uv run etlatlas extract --tool adf path/to/adf-repo     # find embedded SQL in any ADF git export
uv run --extra bench etlatlas survey path/to/sql --dialect tsql --out survey.md   # check your own SQL
uv sync --extra bench && uv run etlatlas bench          # score the parsers (FlowScope needs Node 22)
```

Runners whose tool is not installed are skipped. The `sqlparser` runner (the clouddwau fork of sqlparse) runs
once it is installed into the environment, e.g. `uv pip install "clouddw-sqlparser @ git+https://github.com/clouddwau/sqlparse@main"`.

sqlparse itself reports no lineage, so the `sqllineage-sqlparse` and `sqllineage-sqlparser` runners score it and
the fork at L3/L4 through sqllineage's sqlparse-based `non-validating` analyzer. Both run the same sqllineage
code, each in its own subprocess, so any difference between them comes from the parser. The second needs the
fork installed.

From Python (e.g. in a pytest suite):

```python
import etlatlas, pytest

@pytest.mark.parametrize("case", etlatlas.cases(dialect="tsql"), ids=lambda c: c.id)
def test_split(case):
    for stmt in case.statements():   # [{"text", "type", ...}]
        ...
```

Other languages can use the JSON bundle attached to each release (`etlatlas export --target bundle`).

### Checking your own SQL

`etlatlas survey` reads a folder of SQL files that have no expected results and reports:
- which registry features the SQL uses, and which of them no ETLAtlas case covers
- statements that get no ETLAtlas statement type, or that sqlglot cannot parse
- files that no parser can parse, and files where the parsers disagree

Features are found with the `detect` rule on each entry in `registry/features/`. The report gives file paths,
line numbers, keywords and counts only: add `--show-sql` to include SQL snippets, table names and parser messages.
`--strict` exits 1 if anything is not understood, for use in CI, and `--format json` gives the full result.

## Status

- [x] Phase 0: schemas v1, tooling, CI
- [x] Phase 1: Microsoft stack (T-SQL, Azure SQL, Synapse dedicated/serverless, Fabric Warehouse; ADF, Synapse pipelines)
- [x] Phase 2: Snowflake, Databricks, BigQuery, Redshift; SSIS, Informatica PowerCenter
- [x] Phase 3: Teradata (+BTEQ), Oracle; Informatica IDMC, Talend, DataStage, Matillion, ADF Mapping Data Flow; OpenLineage export

See [docs/coverage.md](docs/coverage.md) for what is covered and [docs/scoreboard.md](docs/scoreboard.md) for how
each parser does. Registry and format entries marked "unverified" in their `notes` still need checking against
vendor documentation.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Licensed under Apache-2.0.
