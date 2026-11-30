# SQL Server Integration Services (SSIS) package format

Scope: `.dtsx` package XML, package format version 8 (SQL Server 2012 and later). Lineage-relevant parts only.

## Object model and references

- **Package** (`DTS:Executable`, `DTS:ExecutableType="Microsoft.Package"`) is the XML root. It owns:
  - `DTS:ConnectionManagers`: named connections. A component or task points to one by `connectionManagerID` (e.g. `Package.ConnectionManagers[SalesDb]`) or by the GUID in `DTSID`.
  - `DTS:Variables`: `User::` and system variables. Referenced from expressions as `@[User::Name]`.
  - `DTS:Executables`: control-flow nodes, in order set by `DTS:PrecedenceConstraints` (`From` and `To` hold `refId`s).
- **Execute SQL Task** (`Microsoft.ExecuteSQLTask`): SQL text sits in the task's `SQLTask:SqlTaskData` element.
- **Data flow task** (`Microsoft.Pipeline`): its `DTS:ObjectData/pipeline` holds `components`. Each component has a `componentClassID` (for example `Microsoft.OLEDBSource`, `Microsoft.Lookup`, `Microsoft.DerivedColumn`, `Microsoft.OLEDBDestination`), `properties`, `connections`, `outputs` and `inputs`.
- Components are linked by lineage IDs (`refId` on outputs and columns, `lineageId` / `externalMetadataColumnId` on inputs). Column names in the destination appear as `externalMetadataColumn` entries.

## Where SQL and table references live

| Place | Element / property | Role |
|---|---|---|
| Execute SQL Task text | `SQLTask:SqlStatementSource` attribute | script |
| Execute SQL Task rewritten at run time | `DTS:PropertyExpression[@DTS:Name='SqlStatementSource']` | expression |
| OLE DB Source SQL | component property `SqlCommand` (`Microsoft.OLEDBSource`) | source_query |
| OLE DB Source table | component property `OpenRowset` | table_ref |
| Lookup reference query | component property `SqlCommand` (`Microsoft.Lookup`) | lookup_query |
| OLE DB Destination table | component property `OpenRowset` (`Microsoft.OLEDBDestination`) | table_ref |
| Destination columns | `externalMetadataColumn/@name` | column_mapping |
| Derived Column logic | output column property `Expression` | expression |
| Variable values | `DTS:VariableValue` | other |
| Server and database | `DTS:ConnectionString` on the connection manager | other (no secrets) |

## Parameter and expression syntax

- SSIS expression language: `@[User::Var]` for variables, `@[$Project::Param]` for project parameters, `+` for string concatenation. Expressions can build table names or whole SQL strings.
- Property expressions override a property before the task runs. If one builds SQL, the static text in `SqlStatementSource` is not what runs.
- Source SQL with `?` placeholders gets values from parameter mappings in the component. The mapping does not change the table names; placeholders must be parsed as opaque.

## Lineage pitfalls

- Table names in `OpenRowset` can be a bare name (`dbo.Orders`) or bracketed; normalize before matching.
- Dialect is set per connection manager provider, not per statement. A text file with several connection managers can use more than one dialect.
- Execute SQL Task rows can run a stored procedure (`EXEC`) whose body lives elsewhere in the database.
- Derived Column expressions are SSIS expression language, not T-SQL. Do not parse them as SQL.
- Data flow column lineage needs the `refId` and `externalMetadataColumnId` links; a name-only match is not reliable when a column is renamed by an upstream transformation.
- Package-level `DTS:Variable` values may be overridden at execution time through configurations or the `/SET` option of dtexec, which a static parse cannot see.

## Docs

- SSIS overview: https://learn.microsoft.com/en-us/sql/integration-services/
- Package format spec (MS-DTSX): https://learn.microsoft.com/en-us/openspecs/sql_data_portability/ms-dtsx/2f75e739-ae6d-4b82-9a89-e70f60083362
- dtexec utility: https://learn.microsoft.com/en-us/sql/integration-services/packages/dtexec-utility

Notes: the namespace URI for the DTS and SQLTask prefixes and the exact `componentClassID` strings are taken from the package format spec and common package output; they are not copied from any vendor file. The `externalMetadataColumnId` linkage rules are summarized, not fully verified.
