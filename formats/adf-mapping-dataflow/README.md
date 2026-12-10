# ADF / Synapse Mapping Data Flow

Sources: Microsoft Learn Data Flow Script article (https://learn.microsoft.com/en-us/azure/data-factory/data-flow-script),
the dataflows ARM/Bicep reference (https://learn.microsoft.com/en-us/azure/templates/microsoft.datafactory/factories/dataflows),
and the ADF Tech Community post on scriptLines. Shapes in `examples/` are original and follow those references.

## Syntax choice: json (resource), not text regex
We parse the **JSON resource** and use JSONPath to select `typeProperties.scriptLines` (or the legacy `script`
string) as the DSL input. Reasons:
- `scriptLines` is already a string array, so each DSL line comes out without JSON escape handling.
- A text regex over the raw file would have to undo JSON escaping (`\n`, `\"`) inside the legacy single-line `script`.
- The same file holds sources, sinks and dataset references that a regex would miss or mis-match.
The DSL itself is still parsed by our lineage tool (it is not SQL); the locators only hand it the lines.

## Object model
- **Data flow** (`dataflow/<name>.json`): `properties.typeProperties` holds `sources`, `sinks`, `transformations`
  and the script.
- **Source / sink**: each names a `dataset` by `referenceName`; the stream name in the script is the `name` field.
- **Dataset** (`dataset/<name>.json`): table or query over a linked service. A source can also be an inline dataset
  defined inside the data flow.
- **Linked service**: connection resource; the dataset's `linkedServiceName` points to it.
- **Script**: stream graph in DSL, e.g. `source(...) ~> name`, `stream transform(...) ~> name`, `stream sink(...) ~> name`.

## On-disk / export layout
- ADF Git integration: one JSON file per resource in folders by type (`dataflow/`, `dataset/`, `pipeline/`, `linkedService/`).
- ARM template export contains the same resource bodies inside a template.
- Newer flows use `scriptLines`; older flows use `script`. Both are covered (see `dataflow-script-lines` and `dataflow-script-legacy`).

## Every place SQL, table and column references can live
| Place | Locator id |
|---|---|
| Data flow script lines (sources, derives, joins, aggregates, sinks, inline queries) | dataflow-script-lines |
| Data flow script legacy single string | dataflow-script-legacy |
| Source dataset name | dataflow-source-dataset |
| Sink dataset name | dataflow-sink-dataset |
| Source `query:` option inside the script (`format: 'query'`) | dataflow-source-query |
| Sink `preSQLs:` / `postSQLs:` arrays inside the script | dataflow-sink-pre-sql, dataflow-sink-post-sql |
| Dataset query (SQL-backed dataset) | dataset-query |
| Dataset table name | dataset-table |

Note: an inline source's query and column expressions are inside the DSL, so `dataflow-script-lines` is where most
column lineage lives. Expressions (`derive(...)`, `aggregate(...)`, `join(...)`) are ADF expression language, not SQL.

## Script option locators
A locator with `script_option: {transformation: source|sink|any, option: <name>}` reads one option of the script's
transformations. `select` finds the `typeProperties` object; the script is its `scriptLines` joined with newlines, or
the legacy `script` string. In an `embedded.yaml` the same value is addressed as
`<JSON Pointer>#<stream>.<option>[<n>]`, e.g. `/properties/typeProperties/scriptLines#sales.query` (the stream is the
name after `~>`; `[n]` picks one element of an array option, without it the elements are joined with `;` and a newline).
`etlatlas extract --tool adf-mapping-dataflow` reports hits with that path. Quoting, per the expression language
docs: strings are `'...'` with backslash escapes (a backslash before a quote, another backslash, or `n`), or `"..."` with `{expression}` interpolation (which can
nest quotes). Interpolated parts are kept verbatim, so a case maps them with `bindings.yaml` `replace`
(e.g. `{$tablename}`). The docs show `query:` in the source script (SQL Server connector page) and name
`preSQLs`/`postSQLs` for sinks; the array form `preSQLs:['...']` is the shape the service writes, not spelled out in the docs.

## Parameter and expression syntax
- `$param` references inside DSL expressions and dataset properties; values come from pipeline parameters.
- Column references in expressions are plain names within the stream; `iif`, `sum`, `toString` and similar are
  ADF functions. Pattern-based expressions (`each(match(...))`, `columns()`) need schema to expand.
- Schema drift (`allowSchemaDrift: true`) means columns may not be listed in the DSL; lineage is partial.

## Lineage pitfalls
- A stream name is not a table; resolve it through `sources`/`sinks` to the dataset, then to the table.
- Schema projection `output(...)` lists only declared columns; drifted columns are invisible.
- Rerouted streams (`~> name` reused as input) change the graph; follow names, not line order.
- `scriptLines` is only on newer data flows; a parser must handle both forms.
- The UI "script" view may not match the stored `scriptLines` in some versions (reported in a community comment).

## Doc links
- Data flow script: https://learn.microsoft.com/en-us/azure/data-factory/data-flow-script
- Dataflows resource: https://learn.microsoft.com/en-us/azure/templates/microsoft.datafactory/factories/dataflows
- JSON format (inline datasets): https://learn.microsoft.com/en-us/azure/data-factory/format-json
