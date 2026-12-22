# ETLAtlas

[![PyPI](https://img.shields.io/pypi/v/etlatlas)](https://pypi.org/project/etlatlas/)
[![validate](https://github.com/clouddwau/ETLAtlas/actions/workflows/validate.yml/badge.svg)](https://github.com/clouddwau/ETLAtlas/actions/workflows/validate.yml)
[![scoreboard](https://img.shields.io/badge/scoreboard-online-0b5cad)](https://clouddwau.github.io/ETLAtlas/)

**A test corpus and benchmark for SQL and ETL lineage parsers.**

Lineage tools read SQL to work out which tables and columns feed which. They are usually tested on the
ANSI-ish SQL their authors write, and then meet T-SQL without semicolons, Snowflake `$$` bodies, BTEQ
dot-commands, or SQL buried in an Azure Data Factory pipeline. ETLAtlas collects those cases with the answer
the database or ETL tool really gives. You can see where a parser stands, and catch regressions when it changes.

- **184 cases** in **16 SQL dialects** (T-SQL, Azure SQL, Synapse dedicated and serverless, Fabric
  Warehouse, Snowflake, Databricks, BigQuery, Redshift, Teradata and BTEQ, Oracle, PostgreSQL, MySQL, Spark SQL, Trino) and **10 ETL formats** (Azure
  Data Factory and Mapping Data Flow, Synapse pipelines, SSIS, Informatica PowerCenter and IDMC, Talend,
  DataStage, Matillion, dbt).
- **Expected results in layers**, so each tool is scored only on what it claims to do.
- **11 parser runners benchmarked weekly**: sqlparse, sqlparser, sqllineage, FlowScope, sqlglot, sqlfluff,
  openlineage-sql and DataHub's SQL lineage. The
  [scoreboard and case browser](https://clouddwau.github.io/ETLAtlas/) show the results.
- **Tool-neutral.** Expected results come from vendor documentation or real engine runs, never from a parser.
  See [the rules](https://github.com/clouddwau/ETLAtlas/blob/main/CONTRIBUTING.md#tool-neutrality).

> **Beta.** The case format is stable (`schemas/v1`). Before 1.0, every case will be either verified on the
> real engine or reviewed by a maintainer: the
> [review queue](https://clouddwau.github.io/ETLAtlas/review.html) shows what is left.

| Layer | What is checked | sqlparse | sqllineage | FlowScope | sqlglot | sqlfluff | openlineage-sql | DataHub |
|---|---|---|---|---|---|---|---|---|
| L0 | parses without error | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| L1 | statement split and statement type | ✓ | – | ✓ | ✓ | ✓ | – | – |
| L2 | token spot-checks | ✓ | – | – | ✓ | ✓ | – | – |
| L3 | table lineage | – | ✓ | ✓ | ✓ | – | ✓ | ✓ |
| L4 | column lineage | – | ✓ | ✓ | ✓ | – | ✓ | ✓ |

## Quickstart

```sh
pip install etlatlas
etlatlas list --dialect snowflake               # cases, with tier and features
etlatlas export --target bundle --out out/      # every case as one JSON file, for any language
etlatlas --version                              # version and corpus hash, to cite with your results
```

Test your parser from pytest:

```python
import etlatlas, pytest

@pytest.mark.parametrize("case", etlatlas.cases(dialect="tsql"), ids=lambda c: c.id)
def test_split(case):
    expected = case.statements()        # [{"text", "type", ...}] in source order
    assert [norm(s) for s in my_split(case.sql())] == [norm(s["text"]) for s in expected]
```

Other ways in:
- **Not Python?** Download the JSON bundle from a
  [release](https://github.com/clouddwau/ETLAtlas/releases). See
  [using the bundle](https://github.com/clouddwau/ETLAtlas/blob/main/docs/using-the-bundle.md).
- **Your parser on the scoreboard:** see
  [adding a runner](https://github.com/clouddwau/ETLAtlas/blob/main/docs/adding-a-runner.md). Failures become
  [upstream issue drafts](https://github.com/clouddwau/ETLAtlas/blob/main/docs/upstream-issues.md) that a person files.
- **Your own SQL:** `etlatlas survey path/to/sql --dialect tsql` reports which features it uses, which ones no
  case covers, and where the parsers fail or disagree. Install with `pip install "etlatlas[bench]"`.

## What a case looks like

```
corpus/sql/<dialect>/<case>/   case.yaml  input.sql  split.yaml  expected.yaml  [lexical.yaml]
corpus/etl/<tool>/<case>/      case.yaml  input/  embedded.yaml  bindings.yaml  expected.yaml
```

- `input.sql` (or `input/`, the ETL artifact exactly as exported) is what a parser reads.
- `split.yaml` lists the statements by line span, with their types.
- `expected.yaml` lists the datasets each statement reads and writes, and the column edges with OpenLineage
  transform types.
- ETL cases also say where each SQL fragment sits in the artifact (`embedded.yaml`), and the parameter values
  that resolve it (`bindings.yaml`).

[Case format](https://github.com/clouddwau/ETLAtlas/blob/main/docs/case-format.md) defines every field. Browse
real ones in the [case browser](https://clouddwau.github.io/ETLAtlas/cases/index.html).

## Working on ETLAtlas

```sh
git clone https://github.com/clouddwau/ETLAtlas && cd ETLAtlas
uv sync
uv run etlatlas validate                       # schemas, cross-references, spans, secrets
uv run pytest
uv run etlatlas export --target sqllineage --out out/   # also: flowscope, sqlparse, openlineage, bundle, profiles
uv run etlatlas extract --tool adf path/to/adf-repo     # find embedded SQL in any ADF git export
uv sync --extra bench && uv run etlatlas bench          # score the parsers (FlowScope needs Node 22)
uv run etlatlas site --out _site                        # build the website locally
```

Runner notes:
- When a tool fails on a script and returns nothing, everything expected there counts as missed. The scoreboard also
  shows the figures without those units. Scripts in a dialect the tool has no parser for are skipped and counted
  separately. See [how failures score](docs/adding-a-runner.md#1-the-adapter-module).
- `etlatlas bench` skips runners whose tool isn't installed.
- The `sqlparser` runners score [sqlparser](https://github.com/clouddwau/sqlparse), the clouddwau fork of
  sqlparse. Install it with `pip install clouddw-sqlparser`.
- sqlparse itself reports no lineage. The `sqllineage-sqlparse` and `sqllineage-sqlparser` runners score it and
  the fork at L3/L4 through sqllineage's sqlparse-based `non-validating` analyzer. Both run the same code, so
  any difference comes from the parser.

Repository layout:

```
schemas/v1/        JSON Schemas: the versioned contract for every file below
registry/          dialects/ (lexical profile + parser dialect names), tools/, features/, statement-types.yaml
formats/<tool>/    how each ETL format is structured: README.md, locators.yaml, examples/, schema/
corpus/            the cases
src/etlatlas/      Python tooling: validate, export, extract, survey, bench, site
bench/             runners and results (generated by `etlatlas bench`)
docs/              case format, authoring guide, coverage and scoreboard (generated)
```

## Contributing

New cases, corrections and runners are welcome:
- Start with [CONTRIBUTING.md](https://github.com/clouddwau/ETLAtlas/blob/main/CONTRIBUTING.md) and the
  [authoring guide](https://github.com/clouddwau/ETLAtlas/blob/main/docs/authoring-guide.md).
- Found a wrong expected result? Open a
  [wrong expectation](https://github.com/clouddwau/ETLAtlas/issues/new?template=wrong-expectation.yml) issue with
  documentation or an engine run.

Versions follow [docs/versioning.md](https://github.com/clouddwau/ETLAtlas/blob/main/docs/versioning.md), and
changes are in the [CHANGELOG](https://github.com/clouddwau/ETLAtlas/blob/main/CHANGELOG.md). If you publish
results, please cite the version
([CITATION.cff](https://github.com/clouddwau/ETLAtlas/blob/main/CITATION.cff)).

Licensed under Apache-2.0.
