# Case format

The JSON Schemas in [`schemas/v1/`](../schemas/v1) are authoritative; this page explains them.

## case.yaml

```yaml
id: sql/synapse-serverless/cetas-openrowset-parquet   # = path under corpus/, never changes (old ids go in aliases)
title: CETAS over OPENROWSET with a wildcard path
dialect: synapse-serverless      # sql cases; etl cases use `tool:`
features: [cetas, openrowset-bulk]   # ids from registry/features/; validate checks each one's detect rule matches
scenario: lake-to-curated        # optional: groups equivalent cases across dialects
tier: standard                   # smoke | standard | hard
catalog: ../_catalogs/lake.yaml  # optional schema context
expect: {level: column}          # none | table | column; file names default to the ones below
provenance: {origin: authored, reviewed: true, reference: https://learn.microsoft.com/...}
```

### Trust fields (`provenance`)

| Field | Meaning |
|---|---|
| `reviewed` | `true` once a person has checked the expectations. |
| `reviewed_by`, `reviewed_on` | Who and when (`YYYY-MM-DD`). Required when `reviewed: true`. |
| `ai_reviewed` | An independent AI review: `reviewer` (the model), `date`, `sources` (vendor doc URLs it checked against, at least one) and optional `notes`. Never sets `reviewed`. |
| `verified` | Optional list of runs on a real engine. Each entry has `engine`, `version`, `date` (`YYYY-MM-DD`), `harness` (for example `etlatlas verify 0.3.0`), `checks` and an optional `notes`. |

`checks` is a non-empty, duplicate-free list from `parse`, `compile`, `execute`, `execute-seeded`, `lineage-trace`.
A case is **engine-verified** when one entry's checks include `execute`, `execute-seeded` or `lineage-trace`
(parse and compile alone do not count); else **reviewed** when `reviewed: true` and `reviewed_by` is set (a maintainer);
else **ai-reviewed** when `ai_reviewed` is set (a model that did not write the case checked it against vendor docs). The rule is
`etlatlas.core.trust_status`; the site uses it for its badges and review queue. `etlatlas validate --require-trust`
reports an error for every case that has none of the three.

Defaults: `input.sql` (sql) or `input/` (etl), `split.yaml`, `lexical.yaml`, `expected.yaml`, `embedded.yaml`, `bindings.yaml`.

## split.yaml (L1, required for sql cases)

Statements in source order. `lines: "3-9"` covers whole lines; `start`/`end` (`line:col`, 1-based, inclusive) cover
partial lines. Batch separators (`GO`, `/`), `DELIMITER` lines with the delimiters they set, and blank lines sit outside
every span; a tool that reports them as statements loses nothing. `type` comes from
[`registry/statement-types.yaml`](../registry/statement-types.yaml), which maps each type to each tool's own label,
or to a list of labels when the tool names different forms of the type differently (any one of them is correct).
Statements are compared after removing comments, collapsing whitespace and dropping a trailing `;`.

## lexical.yaml (L2, optional)

`checks: [{at: "line:col", text: "@run_date", class: variable}]`. Classes are neutral (keyword, identifier, variable,
parameter, string, number, comment, operator, function); adapters map them to each tool's token types.

## expected.yaml (L3/L4)

```yaml
datasets:                        # key -> table name (shorthand) or {namespace, name, kind}
  src: dbo.sales_staging
  raw: {namespace: "abfss://raw@lake.dfs.core.windows.net", name: /sales/*.parquet, kind: file}
processes:                       # one per SQL statement, or per ETL activity / transformation
  - id: s0
    kind: statement              # statement | activity | transformation | job
    statement: 0                 # index into split.yaml
    reads: [src]
    writes: [raw]
    columns:
      - {to: raw.amount, from: [src.amount], transform: direct/identity}
      - {to: raw.amount, from: [src.region], transform: indirect/filter}
```

- Dataset names follow OpenLineage naming; transforms use OpenLineage `DIRECT`/`INDIRECT` types and subtypes.
- Column edges connect real datasets (tables, files, temp tables), never CTEs or subqueries.
- `required` defaults to `true` for `direct/*` and `false` for `indirect/*`. Optional edges are neither credited
  when missing nor penalised when present.
- Name matching is by dotted suffix, so a tool reporting `dbo.t` matches `lake.dbo.t`.

## ETL cases

- `input/` holds the artifact exactly as exported (e.g. ADF git layout), with secrets replaced by placeholders.
- `embedded.yaml` lists each SQL fragment: `file`, `locator` (JSON Pointer for JSON/YAML, XPath for XML, regex for
  text), `role`, `dialect`, `sql` (the fragment after resolving expressions with `bindings.yaml`), optional inline
  `split`, and the `process` it belongs to. `etlatlas validate` checks that each locator resolves to text equal to `sql`.
- `bindings.yaml` gives parameter values: `parameters`, `variables`, `item`, `dataset`, `linkedService`,
  `globalParameters`, `functions` (for ADF expressions) and `replace` (literal substitutions such as `$$LOAD_DATE`).
  For Talend, `context` holds context variables, and Java string expressions (`"..." + context.x + "..."`) are
  evaluated. Activity outputs for ADF go under `activity.<name>`.
- SQL-only tools are scored on fragments at L1. `expected.yaml` describes the whole job for ETL-aware tools.
