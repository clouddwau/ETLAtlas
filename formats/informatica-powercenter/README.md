# Informatica PowerCenter repository export (POWERMART XML)

Scope: XML export of repository objects (folders, sources, targets, mappings, sessions, workflows). Lineage-relevant parts only.

## Object model and references

- **REPOSITORY** > **FOLDER**: all objects are scoped to a folder. Shortcuts and reusable objects reference a folder by name.
- **SOURCE** and **TARGET** define table structures (`NAME`, `OWNERNAME`, `DBDNAME`, `DATABASETYPE`) with `SOURCEFIELD` / `TARGETFIELD` columns.
- **MAPPING** holds:
  - **TRANSFORMATION** elements (typed: `Source Qualifier`, `Lookup Procedure`, `Expression`, and others), each with `TRANSFORMFIELD` ports.
  - **INSTANCE** elements placing sources, targets and transformations in the mapping. `TRANSFORMATION_NAME` ties an instance to its transformation.
  - **CONNECTOR** elements linking `FROMINSTANCE.FROMFIELD` to `TOINSTANCE.TOFIELD`. These are the column lineage edges.
- **SESSION** runs one mapping (`MAPPINGNAME`). Its `SESSIONEXTENSION` elements name a source or target instance and carry `ATTRIBUTE` settings such as pre and post SQL.
- **WORKFLOW** contains **TASKINSTANCE** entries (`TASKNAME`, `TASKTYPE`) that point to sessions.

## On-disk and export layout

- One XML file per export, grouped by folder. An export may include several folders and objects of all types.
- Exported with Repository Manager or Designer, or with `pmrep objectexport` (see docs link). The export is a POWERMART document; the DTD ships with the release.
- Import/export keeps the object names above; a deployed copy may use different folder names.

## Where SQL and table references live

| Place | Element / attribute | Role |
|---|---|---|
| Source Qualifier SQL override | TRANSFORMATION[@TYPE='Source Qualifier'] / TABLEATTRIBUTE[@NAME='Sql Query'] / @VALUE | sql_override |
| Source table | SOURCE/@NAME (with OWNERNAME, DBDNAME) | table_ref |
| Lookup override | TRANSFORMATION[@TYPE='Lookup Procedure'] / TABLEATTRIBUTE[@NAME='Lookup Sql Override'] | lookup_query |
| Lookup table (no override) | TABLEATTRIBUTE[@NAME='Lookup table name'] | not selected (plain table name) |
| Port expressions | TRANSFORMFIELD/@EXPRESSION in Expression transformations | expression |
| Column lineage | MAPPING/CONNECTOR | column_mapping |
| Target table | TARGET/@NAME | table_ref |
| Session pre-SQL | SESSION//ATTRIBUTE[@NAME='Pre SQL'] | pre_script |
| Session post-SQL | SESSION//ATTRIBUTE[@NAME='Post SQL'] | post_script |

## Parameter and expression syntax

- Mapping parameters `$$Name` and session parameters `$Name` can appear in SQL overrides and table names. They are resolved from the parameter file or mapping defaults.
- Port expressions use PowerCenter functions (for example `IIF`, `ISNULL`). Parse them as expressions, not SQL.
- Overrides are not validated by the Designer. Text can be invalid SQL until the session runs.

## Lineage pitfalls

- A connector names the instance, not the transformation: resolve `TOINSTANCE` through `INSTANCE/@TRANSFORMATION_NAME` first.
- Source Qualifier overrides replace the generated query. Ports still show the original columns, so the override text, not the ports, decides which columns are read.
- Pre and post SQL belong to the session and run on a connection, so the same text can run against source or target.
- Lookup overrides replace the lookup table query. A lookup with no override reads the lookup table directly.
- Parameter-file values can change table names, which a static export cannot show.

## Docs

- Exporting objects: https://docs.informatica.com/data-integration/powercenter/10-5/repository-guide/exporting-and-importing-objects/exporting-objects.html
- Source Qualifier SQL query: https://docs.informatica.com/data-integration/powercenter/10-5/transformation-guide/source-qualifier-transformation/adding-an-sql-query.html
- pmrep objectexport: https://docs.informatica.com/data-integration/powercenter/10-4-1/command-reference/pmrep-command-reference/objectexport.html

Notes: element and attribute names are taken from observed exports and the public docs topics above; the Lookup and session attribute names (`Lookup Sql Override`, `Pre SQL`, `Post SQL`) and `EXPRESSION` on TRANSFORMFIELD are not confirmed against the DTD of any release. Rechecked 2026-12-10: the Repository Guide confirms that
`powrmart.dtd` governs the export file (https://docs.informatica.com/data-integration/powercenter/10-5/repository-guide/exporting-and-importing-objects/the-xml-and-dtd-files.html), but no public docs page lists its attribute names, and
docs.informatica.com refused automated fetches. Check `powrmart.dtd` from a PowerCenter client install.
