# Talend Data Integration job format

Talend Open Studio and Talend Studio (now Qlik Talend Studio) store each job as XML in an `.item`
file. The companion `.properties` file holds version and author metadata, and `.screenshot` holds
the canvas image. Java code is generated from the design when a job is built. The generated code
is derived output, so lineage should read the `.item` file.

Docs: https://help.qlik.com/talend/en-US/studio-user-guide/8.0-R2024-05/exporting-job.md
Component reference: https://help.qlik.com/talend/en-US/components/8.0/jdbc/tjdbcinput-standard-properties

## Object model

- **Job**: the root `talendfile:ProcessType` element. Attributes give the job name and version.
  Child elements are `context`, `node`, `connection`, and sometimes `subjob` or `routine` references.
- **Node**: one component instance. `componentName` (tDBInput, tDBOutput, tMap, tDBRow, ...) and
  `uniqueName` identify it. Child `elementParameter` elements hold the settings, each with `name`
  (QUERY, TABLE, DRIVER, HOST, ...), `field` (widget type) and `value`.
- **Metadata**: a `metadata` child of a node, with one `column` per field. It gives the schema of
  the FLOW connector, not the SQL.
- **Connection**: links `source` and `target` nodes by `uniqueName`. `connectorName` is `FLOW` for
  rows, `OnSubjobOk` / `OnComponentOk` for triggers, and `Iterate` for loops. The label and
  metaname identify which output of a multi-output node is used.
- **Context**: named groups of `contextParam` values. Code refers to them as `context.<name>`.
- **tMap**: inputs are connections into the node. Each output column is a `mapperTableEntries`
  element with a Java `expression`.
- **Repository items**: shared connections, schemas and contexts stored as separate `.item` files.
  A node may reference one by id instead of carrying its own settings.

## On-disk and export layout

- Studio workspace: `<workspace>/<project>/process/<Job>_<version>.item` and `.properties`.
- Exporting a job from Studio gives a ZIP. Sources (`.item`, `.properties`, `.java`) are included
  only when the export option asks for them.
- Talend Management Console (cloud) publishes built artifacts. The `.item` source is generally
  absent from those artifacts, so lineage on cloud-only builds may be impossible.
- Passwords are often stored encrypted in `value` attributes (`id_Password`). Do not decode them
  or copy them into the corpus.

## Where SQL and references live

| Place | Element and attribute | Notes |
|---|---|---|
| Custom query, input | `node[@componentName='tDBInput']/elementParameter[@name='QUERY']` | Java string expression, may concatenate context values |
| Table read, input | `elementParameter[@name='TABLE']` on tDBInput | Plain table name as a quoted literal |
| Table write, output | `elementParameter[@name='TABLE']` on tDBOutput | Target of lineage |
| Free SQL | `elementParameter[@name='QUERY']` on tDBRow (and tDBSQLRow) | Statements run per trigger; may be DDL |
| Column mapping | `mapperTableEntries/@expression` inside tMap | Java; names come from the `name` attribute |
| Column schema | `metadata/column/@name` | Supplies column lists for SELECT * expansion |
| Parameters | `context/contextParam/@value` | Resolve `context.<name>` before parsing SQL |

## Parameter and expression syntax

- `context.<name>` is substituted at runtime. Replace it with the default context value when the
  design provides one. Otherwise keep it as an unknown placeholder.
- Java string concatenation (`"SELECT ... FROM " + context.schema + ".t"`) is common. Evaluate it
  statically only when every piece is a literal or a context value.
- Element values are XML-escaped (`&quot;` for a double quote). Unescape before parsing.
- Java methods in tMap expressions (`trim()`, `toUpperCase()`, `Numeric.sequence()`) are not SQL.
  Treat them as opaque column expressions and record the input columns they reference.
- Row references: `row1`, `row2` name the input connections in tMap, matching the connection labels.

## Lineage pitfalls

- QUERY text lives in an attribute value, so XML-escaping and Java concatenation must be resolved
  before any SQL parser sees it.
- A tDBInput without QUERY reads the whole TABLE. Its columns come from metadata, not the SQL.
- tMap joins and lookups (`lookup` inputs, join keys) are configured in the tMap UI and stored in
  separate elements. The locators here cover expressions only. Join-key lineage needs a locator
  added once the element shape is verified against a real export.
- Trigger connections (OnSubjobOk) carry order, not data. Record them as control flow.
- Multiple nodes may use the same table. Map each source to its own `uniqueName`.
- Repository references: a node may point to a shared connection, so the database driver used for
  dialect detection may live in another `.item` file.

## Locators

See `locators.yaml`. Selects use `local-name()` so that the namespace prefix on the root does not
need to be declared.

## No public specification

Element and attribute names for tMap internals, `componentVersion`, and `field` values were taken
from exported examples and public component docs, not from a Talend schema file. Check them
against a real export before relying on counts. Rechecked 2026-12-10: the Studio user guide
(https://help.qlik.com/talend/en-US/studio-user-guide/8.0-R2026-11/exporting-items) covers exporting
items, but no public Talend or Qlik page documents the `.item` XML schema.
