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
3. **Grouping** by runner and root cause. The signature is the error message with line and column numbers, quotes, identifiers
   and numbers stripped; for messages too generic to group by ("Found unparsable section"), the dialect and the feature tag most
   of the failing cases share; otherwise the case itself. The draft id is `runner:kind:slug-hash`.
4. **Draft**: title, body in the project's own issue style, the smallest affected case as repro, a snippet of at most ten lines
   that calls the tool directly (no ETLAtlas), expected versus actual, the other affected cases linked to their site pages,
   an evidence line and a closing note.
5. **Tier**: `ready` when every affected case is engine-verified or reviewed by a person (`trust_status`), otherwise
   `needs a look`. The body says which, so a reader knows whether the expectation was run on the engine.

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
| `sqllineage-intermediate-tables` | Intermediate tables sqllineage lists apart; the adapter reports them as read and write. |
| `datahub-select-only-columns` | DataHub's stated limit: column lineage only for select-like statements. |
| `datahub-catalog-not-passed` | The adapter builds a `SchemaResolver` from the case catalog but does not pass it to DataHub, so schema-dependent column lineage is not DataHub's to answer. |

The last one is an adapter bug that is deliberately not fixed in this change, because fixing it changes scores.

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

**Pins.** The bench does not install the latest release of everything: `uv sync` follows `uv.lock`, `sqlparse` is pinned in
`pyproject.toml`, FlowScope in `bench/runners/flowscope/package.json`, while `clouddw-sqlparser` is unpinned. A draft states the
version it was found on.
