# IBM DataStage job format

IBM InfoSphere DataStage exports design objects from a project as a text file with the `.dsx`
extension, or as XML with `.isx` (exported through ISTOOL or the Information Server Manager). The
`.dsx` file is the form covered here. The XML form exists but is not covered by the locators.

Docs: https://www.ibm.com/docs/en/DSXDOC/dstage/dsnav/topics/download-import-flows.html
Migration notes: https://www.ibm.com/docs/SSQNUZ_5.4.x/dstage/dsnav/topics/migration.html

## Object model

- **Project**: the container. Jobs, shared containers, table definitions and parameter sets sit
  inside it.
- **Parallel job**: stages joined by links. Rows flow along links.
- **Sequence job**: control flow. It runs jobs and activities, such as an ExecuteCommand activity.
- **Stage**: a named unit with properties. Connector stages (Oracle, Db2, and others) carry SQL and
  table properties. Transformer stages carry column derivations.
- **Link**: a row flow between two stages, carrying a column set.
- **Table definition**: reusable column metadata. Connector stages may reference one.
- **Parameter set**: named values referenced as `#name#`.
- **Shared container**: reusable sub-flow whose stages are nested in another job.

## On-disk and export layout

- Classic `.dsx`: one text file per export. It starts with a `BEGIN HEADER` block, then one
  `BEGIN DSJOB` block per job and object. Records are `BEGIN DSRECORD` blocks, and properties are
  `BEGIN DSSUBRECORD` blocks with `Name` and `Value` lines.
- Classic `.isx`: the same content as XML, produced by ISTOOL or the Information Server Manager.
- NextGen on IBM Cloud Pak for Data: flows are exported as a ZIP archive that includes dependencies
  such as connections and parameter sets. Passwords can be left out with an option. The internal
  file layout inside that ZIP has not been inspected for this entry.
- Dependencies (table definitions, parameter sets) may be exported in the same file or alongside it.

## Where SQL and references live

| Place | Property name | Notes |
|---|---|---|
| Connector stage read SQL | `<SelectStatement>` inside the `XMLProperties` value | Dialect from the record's `StageType` (`ODBCConnectorPX`, `OracleConnectorPX`, ...) |
| Connector stage table | `<TableName>` inside `XMLProperties` | Read or write depends on the link direction |
| Pre-load SQL | `<before>` inside `<BeforeAfter>` in `XMLProperties` | Runs before the stage writes |
| Transformer column logic | `Derivation "..."` line in an output column sub-record | BASIC-style expression over link columns |
| Sequence command | `Command` | Shell or program call, opaque to SQL parsers |
| Parameters | `#name#` inside any of the above | Resolve from the parameter set |

## Expression syntax

- Derivations use DataStage BASIC functions and link-qualified columns (`lnk_src.CUST_ID`).
  Function names differ from SQL (`Trim`, `Len`, `If ... Then ... Else`), so translate with care.
- Stage variables are computed once per row and can be reused in later derivations. Track them by
  name, and treat them as intermediate columns.
- `#param#` markers are substituted at run time. Keep them as placeholders in lineage output.
- Connector SQL may contain `?` or named markers for parameters or lookups, depending on the
  connector.

## Lineage pitfalls

- A connector stage's SQL is the source of truth for reads. The table name on the link can be a
  different object from the one in SQL. Record both.
- Transformer derivations map many columns in one stage. Column names on the output link decide the
  target column.
- Shared containers hide stages. Resolve them to the containing job before tracing.
- Sequence jobs order other jobs. They carry control flow, not column lineage.
- Command activities run external scripts. Record them without parsing the script as SQL.
- Passwords appear as sub-record values. Redact them and never copy them into the corpus.

Connector stages keep all their properties in one XML document, stored as the sub-record named
`XMLProperties`. The value is either a quoted one-line string or a multi-line block between `=+=+=+=`
markers. SQL and table names are CDATA sections inside it (`<![CDATA[...]]>`), so they need no entity
unescaping. Seen in public exports, not in IBM documentation: see the notes in `locators.yaml`.
The `AfterSQL` counterpart of `<before>` was not seen in any public export and has no locator.

## Locators

See `locators.yaml`. Selects are regular expressions over the whole text, because `.dsx` is not XML.
The connector layout comes from public `.dsx` exports and test fixtures on GitHub (2026-12-11), not from an
IBM specification. Re-check against a real export from your version.

## No public specification

The full `.dsx` property layout (record identifiers, the `Command` sub-record of sequence activities,
connector element names other than the ones listed above), escape rules for quotes inside values, and the internal layout of NextGen ZIP archives. The XML `.isx` form is
documented only by name here. Rechecked 2026-12-10: IBM documents the `dsexport` command
(https://www.ibm.com/docs/en/iis/11.7.0?topic=objects-dsexport-command) but no public IBM page found
specifies the `.dsx` record layout, so only a real export can settle it.
