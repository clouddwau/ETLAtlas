# Using the JSON bundle

The bundle is the whole corpus in one JSON file: every case with its input and expected results, plus the
registry. Use it to test a parser written in any language, with no Python and no ETLAtlas install.

## Getting it

- Download `etlatlas-corpus-<version>.json` from a [release](https://github.com/clouddwau/ETLAtlas/releases).
- Or build it yourself: `etlatlas export --target bundle --out out/`.

Each release also has `etlatlas-profiles-<version>.json`. It is the smaller registry slice that a splitter or
tokenizer needs: each dialect's lexical profile and parser dialect names, plus the statement types.

Pin the version you test against. Cases are added and corrected between releases (see
[versioning](versioning.md)), so a score means something only next to the corpus it was measured on.

## Top level

```json
{
  "version": "0.2.0",
  "schema_version": "v1",
  "corpus_sha256": "49eada1e7478...",
  "registry": {"dialects": {...}, "tools": {...}, "features": {...}, "statement_types": {...}},
  "cases": [...]
}
```

`corpus_sha256` identifies the exact corpus content. `etlatlas --version` and the files `etlatlas bench` writes
report the same hash, so you can cite it next to your results.

`registry` holds the entries from [`registry/`](../registry): dialects with `extends` already resolved, ETL
tools, features and statement types. The JSON Schemas in [`schemas/v1/`](../schemas/v1) describe each one.

## A SQL case

```json
{
  "id": "sql/azure-sql/cross-apply-openjson",
  "manifest": {"id": "...", "title": "...", "dialect": "azure-sql", "features": [...], "tier": "standard", "provenance": {...}},
  "input": "INSERT INTO stg.event_items ...",
  "catalog": {"default_schema": "dbo", "tables": [{"name": "dbo.events", "columns": ["event_id int", "payload nvarchar(max)"]}]},
  "split": {"statements": [{"lines": "1-5", "type": "insert"}]},
  "lexical": {"checks": [{"at": "3:12", "text": "@run_date", "class": "variable"}]},
  "lineage": {"datasets": {...}, "processes": [...]}
}
```

- `input` is the script. Run your parser on it with the dialect named in `manifest.dialect`. The dialect's
  `parser_dialects` in the registry maps it to the names some parsers use.
- `catalog` is the schema context (tables and columns) that a lineage tool needs to resolve `SELECT *` and
  unqualified columns. It is present only when the case has one.
- `split` (L1) lists the statements in source order. `lines: "3-9"` covers whole lines, and `start`/`end`
  (`line:col`, 1-based, inclusive) cover partial lines. Batch separators such as `GO` and `/`, and MySQL
  `DELIMITER` lines with the delimiters they set, sit outside every span. Compare statement text after removing
  comments, collapsing whitespace and dropping a trailing `;`.
- `lexical` (L2) checks the token class at a position.
- `lineage` (L3/L4) gives datasets, then processes (one per statement), each with `reads`, `writes` and column
  edges. Edges whose `transform` starts with `indirect/` are optional unless `required: true`.

[case-format.md](case-format.md) defines every field.

## An ETL case

ETL cases have no `input`. Instead they have:

- `input_files`: `{relative path: file content}` for the exported artifact, such as an ADF pipeline JSON or an
  SSIS `.dtsx`.
- `embedded`: where each SQL fragment sits in those files (a JSON Pointer, XPath or regex locator).
- `bindings`: the parameter values used to resolve expressions in the fragments.
- `fragments`: each fragment already resolved, with `id`, `role`, `dialect`, `text`, `process`, and an inline
  `split` where the case has one.
- `lineage`: the lineage of the whole job, across activities.

A SQL-only parser can score itself on `fragments` (text plus split). An ETL-aware tool reads `input_files`
itself and compares with `lineage`.

## Example: scoring a splitter in JavaScript

```js
import fs from "node:fs";
const bundle = JSON.parse(fs.readFileSync("etlatlas-corpus-0.2.0.json", "utf8"));
const norm = s => s.replace(/--[^\n]*|\/\*[\s\S]*?\*\//g, " ").replace(/\s+/g, " ").trim().replace(/;$/, "").trim();
const lines = (text, st) => text.split("\n").slice(+st.lines.split("-")[0] - 1, +(st.lines.split("-")[1] ?? st.lines)).join("\n");

for (const c of bundle.cases.filter(c => c.split)) {
  const expected = c.split.statements.filter(s => s.lines).map(s => norm(lines(c.input, s)));
  const actual = mySplitter(c.input, c.manifest.dialect).map(norm);
  // compare expected with actual
}
```

Statements with partial-line spans (`start`/`end`) need column slicing as well. The Python version is
`etlatlas.core.span_text`.
