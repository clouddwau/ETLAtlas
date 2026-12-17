# Upstream issue drafts

The [Issues page](https://clouddwau.github.io/ETLAtlas/issues.html) turns benchmark failures into issue drafts for each
tool's own repository. **Nothing is ever filed automatically.** Every draft has an "Open on GitHub" link (a prefilled new-issue
page) and a "copy Markdown" button; a person reads it, runs the snippet, and files it, or does not.

```
etlatlas issues [--runner X] [--results DIR] [--format md|json] [--out PATH]
```

## Pipeline

1. **Findings** from `bench/results/*.json`, one per case and kind: `parse-error`, `split`, `table-missed`, `table-extra`,
   `column-missed`, `column-extra`. A unit that did not parse only yields the parse error.
2. **Exclusions** (below) drop what is not the tool's fault.
3. **Client-side directives** (below): a failure that comes only from `GO`, `DELIMITER`, `/`, SQL*Plus, BTEQ or FastLoad/MultiLoad
   lines is dropped, and the repro is rebuilt from the smallest single statement that still fails without them.
4. **Grouping** by runner, dialect and root cause. Nothing groups across dialects for a parse error. The signature is the error
   message with line and column numbers, quotes, identifiers and numbers stripped. For a generic message ("Invalid expression",
   "Unexpected token", "Expected: ...", "Found unparsable section") it also includes the kind of the failing statement
   (`DELETE`, `MERGE`...) and the construct at the error position (`OUTPUT ... INTO`, `OPENROWSET ... BULK`), so one draft is
   one bug in one dialect. When every statement parses alone and only the script fails, the draft is titled
   "statements without a `;` between them fail to parse" and the repro is the two statements around the error. For missed and
   extra edges the signature is the feature tag the cases share, within one dialect; leftover single cases that share a
   feature tag and a statement kind are merged across dialects; otherwise the case itself. The draft id is `runner:kind:slug-hash`.
5. **Draft**: a title that names the construct (`tsql: DELETE ... OUTPUT ... INTO fails to parse`), a body in the project's
   own issue style, the smallest single statement that still fails as repro, a snippet of at most ten lines that calls the tool
   directly (no ETLAtlas), expected versus actual, the other affected cases linked to their site pages with their own trust
   label, an evidence line and a closing note.
6. **Tier** comes from the representative case, the one the repro is built from: `ready` when it is engine-verified or reviewed
   by a person (`trust_status`), otherwise `needs a look`. The body gives every other affected case its own label, so a reader
   knows how each expectation was checked.
7. **Cap**: the site and `etlatlas issues --format md` show the 10 most impactful drafts per project (most affected cases, ready
   first). The rest are marked lower priority, and listed by `--all` and on the project's own overflow page.

### Probes

A repro is only used once the tool has been run on it alone. `etlatlas issues --probe` runs each candidate repro through the
tool's adapter (the same code as the benchmark, on the single statement), repeats while shorter candidates are still needed,
and stores the outcome in `bench/issue-probes.json` (key: runner, case, hash of the SQL; entries for another tool version are
ignored). Without a stored probe a candidate is not trusted: a failure that depends on directives is dropped
as `client-directives-unverified`, and a draft keeps the whole script. The bench workflow runs `--probe` before building the
site. If nothing fails once the directives are removed, there is no draft.

`sqlparser` and `sqllineage-sqlparser` go to [clouddwau/sqlparse](https://github.com/clouddwau/sqlparse), labelled as our fork.
`sqlparse-profile` (an internal variant) and `sqllineage-sqlparse` (sqllineage's deprecated `non-validating` analyzer) have no draft.

## Exclusions

A failure is not drafted when it is more likely ours than the tool's. The list is `EXCLUSIONS` in `src/etlatlas/issues.py`, each
with its reason; `etlatlas issues --format json` counts how many items each removed.

| id | what it removes |
|---|---|
| `runner-failed` | The worker died or gave no answer. |
| `no-dialect` | The adapter had no dialect for the unit: unsupported, not a failure. |
| `sqlglot-own-splitter` | sqlglot has no splitter; the adapter splits at semicolons. |
| `sqlglot-adapter-lineage` | sqlglot has no script lineage; the adapter walks the syntax tree. |
| `openlineage-multiple-writes` | Column edges to one of several written tables, which the adapter drops. |
| `openlineage-select-list-names` | A missed and an extra edge differing only in the target column name (INSERT column-list renaming). |
| `sqlglot-lineage-call` | An error from the adapter's own call to `sqlglot.lineage`, which plain `sqlglot.parse` does not reproduce. |
| `client-directives` | A failure that goes away once `GO`, `DELIMITER`, `/`, SQL*Plus, BTEQ or loader lines are removed (see below). |
| `client-directives-unverified` | The same, where the repro without directives has not been probed yet. |
| `sqllineage-intermediate-tables` | Intermediate tables sqllineage lists apart; the adapter reports them as read and write. |
| `datahub-select-only-columns` | DataHub's stated limit: column lineage only for select-like statements. |
| `datahub-catalog-not-passed` | The adapter builds a `SchemaResolver` from the case catalog but does not pass it to DataHub, so schema-dependent column lineage is not DataHub's to answer. |

The last one is an adapter bug that is deliberately not fixed in this change, because fixing it changes scores.

## Client-side directives

`GO`, MySQL `DELIMITER`, Oracle `/` and SQL*Plus commands, BTEQ dot commands and FastLoad/MultiLoad scripts are read by the
client (sqlcmd, mysql, SQL*Plus, bteq, fastload), not by a SQL parser. A tool is only drafted against for them where its own
documentation says it supports them. `DIRECTIVE_DECISIONS` in `src/etlatlas/issues.py` holds the decision for each tool:

| tool | supports | source and reason |
|---|---|---|
| sqlglot | none | [README](https://github.com/tobymao/sqlglot/blob/HEAD/README.md): SQL in a dialect, nothing about client scripts. The T-SQL tokenizer lists GO as a command keyword without documenting support. |
| sqllineage (and its `sqlparse`/`sqlparser` analyzers) | none | [How it works](https://github.com/reata/sqllineage/blob/HEAD/docs/behind_the_scene/how_sqllineage_work.rst): lineage from SQL statements, no client directive. |
| sqlfluff | GO (tsql), `/` (oracle), DELIMITER (mysql), BTEQ (teradata) | [CHANGELOG](https://github.com/sqlfluff/sqlfluff/blob/HEAD/CHANGELOG.md): `T-SQL: allow leading GO`, `Oracle: Redesign slash as buffer executor`, `add lexer support for DELIMITER and SOURCE`. SQL*Plus only for `WHENEVER` and `SET SCAN`; no FastLoad/MultiLoad. |
| sqlparse, sqlparser (the fork) | split findings kept | [CHANGELOG](https://github.com/andialbrecht/sqlparse/blob/HEAD/CHANGELOG): `Improve splitting of Transact SQL when using GO keyword`. They only split, and statement boundaries are where these lines matter. |
| openlineage-sql | none | [README](https://github.com/OpenLineage/OpenLineage/blob/HEAD/integration/sql/README.md): dialect list, SQL statements only. |
| datahub | GO | [split_statements.py](https://github.com/datahub-project/datahub/blob/HEAD/metadata-ingestion/src/datahub/sql_parsing/split_statements.py) drops GO lines on purpose; nothing for the others. |
| flowscope | none | [dialect coverage](https://github.com/pondpilot/flowscope/blob/HEAD/docs/dialect-coverage.md): SQL syntax per dialect only. |

## The ledger

`bench/issues.yaml` records what a person did with a draft, validated by `etlatlas validate` against
`schemas/v1/issues.schema.json`:

```yaml
version: 1
signatures:
  sqlglot:parse-error:expecting-closing-paren-1a2b3c:
    state: filed            # draft | filed | not-a-bug
    url: https://github.com/tobymao/sqlglot/issues/1234
    date: 2026-12-15
    runner: sqlglot         # lets the entry follow a draft whose grouping changed
    kind: parse-error
    cases: [sql/tsql/example]
  sqlfluff:split:some-other-1a2b3c:
    state: not-a-bug
    reason: documented behaviour
    date: 2026-12-15
```

A filed draft shows its link instead of the button. A not-a-bug draft is hidden. When a filed draft's cases no longer fail on the
runner's benchmarked version, it appears under "Appear fixed" as "appears fixed in <version>". An entry whose id no longer exists
matches by runner, kind and a case in common.

## Upstream map and templates

`bench/upstreams.yaml` (schema `schemas/v1/upstreams.schema.json`) maps each runner to a project, repository, package, and issue
style, and the issue template read from the repository's `.github/ISSUE_TEMPLATE` with read-only `gh api`. Markdown templates are
prefilled with `template=`, `title=` and `body=`. YAML forms can only prefill by field id, and sqlfluff's and OpenLineage's forms
define none, so those links prefill the title and the body is copied. FlowScope has no templates. Its repository,
pondpilot/flowscope, comes from the npm package metadata.

A prefilled link longer than 7500 characters is not offered; the card says so and the copy button still works.

## Latest release and possible duplicates

The bench workflow runs `etlatlas issues --check-upstream` after the bench and before the site. It

- reads each package's latest release from PyPI or npm; a card for results from an older version warns to re-check before filing;
- searches each repository's issues with the workflow's `GITHUB_TOKEN` through the search API, at most 25 requests a minute,
  each query once per job, and shows hits as "possible duplicate: owner/repo#N".

Both are best effort: without a token or the network they are skipped and the page is built without them. The workflow keeps
`contents: read` only.

## Tool versions

**Policy: the bench always runs the latest release of each tool.** `uv.lock` and `bench/runners/flowscope/package.json` are a
floor, not the version used by the weekly run: before benchmarking, `bench.yml` runs `uv lock --upgrade-package` for sqlglot,
sqlfluff, sqllineage and openlineage-sql, and `npm install --no-save @pondpilot/flowscope-core@latest`, inside the
job's checkout only (nothing is committed). `clouddw-sqlparser` and DataHub (its own venv, `ETLATLAS_DATAHUB_PYTHON`) are
installed unpinned, so they are latest too. Without this, bugs a later release fixed (Oracle q-quotes in sqlglot and
sqlfluff, `CREATE MATERIALIZED VIEW` in sqlfluff) kept counting as failures and kept producing issue drafts.

The scoreboard's `Version` column and each `bench/results/<runner>.json` `version` field state the exact version a runner used;
a draft states the version it was found on.

Exceptions and notes:

- `sqlparse` stays hard-pinned `==0.6.1` in `pyproject.toml`: the pin dates from the first commit and no reason is recorded
  (`git log -S`, CHANGELOG, comments), but 0.6.1 is also the latest release today, so nothing is held back. It is the one
  benchmarked tool that does not follow "latest" automatically: when sqlparse releases, bump the pin and refresh the results.
- `acryl-datahub` pins its own `sqlglot` (30.22.x), so `pyproject.toml` declares the `bench` and `datahub` extras as
  conflicting (`[tool.uv] conflicts`); otherwise the DataHub extra would hold the sqlglot runner back in `uv.lock`.
- To refresh committed results locally, run the same three upgrade commands, then `uv run etlatlas bench`.
