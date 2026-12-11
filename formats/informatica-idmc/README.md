# Informatica IDMC (IICS Data Integration)

Status: partly verified against one real export, 2026-12-11. The container layout and the mapping JSON skeleton
(`content.transformations[]`, `advancedProperties`, `dataAdapter.object.customQuery`, `links`) were checked against a
public IICS export package. Informatica does not publish this format, so placements the real export leaves empty are
marked "not seen in a vendor export" below.

Evidence (public, pinned):
- Real export package: https://github.com/farmanAbbasi/FlaskAppForIICS/tree/8c0753fe1e2f65ee90dc4abc5de25e528f0c3973/export_file
  (a flat-file mapping `farman_new_mapping.DTEMPLATE.zip`; `customQuery`, `Pre SQL` and `Post SQL` present but empty).
- Third-party generator tested against a live org (not a vendor source): https://github.com/michelepalestro-cmd/informatica-idmc-headless-plugin/tree/f8c875524c9c89484321407229b774f5709005db/toolkit/mapgen

## Object model
- **Project folder / organization**: assets live in folders inside one org.
- **Mapping** (`mappingTemplate`, exported as `DTEMPLATE`): `content.transformations[]` plus `content.links[]`.
- **Transformation**: each has a `name`, `advancedProperties[]` and a numeric `$$class` that indexes
  `metadata.$$classInfo` (for example `...tmplsource.TmplSource`, `...tmpltarget.TmplTarget`, `...tmpllookup.TmplLookup`).
  There is no type string.
- **Connection**: separate object in the package (`SYS/<name>.Connection.zip`); a transformation's
  `dataAdapter.connectionId` is `saas:@<id>`.
- **Mapping task**: runtime wrapper that runs a mapping with overrides. Taskflows chain tasks.
- **Parameter**: `$$NAME` values set by parameter file, task or default.

## On-disk / export layout (seen in a real package)
- Export with `POST /public/core/v3/export`, poll, then download `/package` as a ZIP:
  - `exportMetadata.v2.json`, `exportPackage.chksum`, `ContentsofExportPackage_<job>.csv` (objectPath, objectName, objectType, id)
  - `Explore/<project>.Project.json` and `Explore/<project>/<mapping>.DTEMPLATE.zip`
  - `SYS/<name>.Connection.zip`, `SYS/<name>.AgentGroup.zip`
- Each `.DTEMPLATE.zip` contains `mappingTemplate.json`, `fileRecord.json`, `metadata.meta`, `bin/@2.bin` (a JPEG preview)
  and `bin/@3.bin`, which is the mapping as JSON: `{"content": {...}, "metadata": {"$$classInfo": {...}}}`.
- The extractor reads only `*.json`, so unzip the package and copy `bin/@3.bin` to `bin/@3.json` first.
- `includeDependencies` defaults to true; schedules are not exported. UI guide says 800 objects per file, REST reference says 1000.
- Our `examples/export/Explore/Sales/m_order_totals.DTEMPLATE/` follows this layout, unzipped, with a relational
  mapping that we wrote; it is not vendor output.

## Every place SQL, table and column references can live
| Place | Locator id | Evidence |
|---|---|---|
| Source custom query | source-sql-query (`dataAdapter.object.customQuery`) | field exists, empty, in a real export; non-empty value not seen in a vendor export |
| Source object / connection | source-table, source-connection | real export (flat file) |
| Lookup custom query | lookup-sql | third-party generator only |
| Expression and aggregator fields | expression-fields, aggregator-fields (`fields[].expression`) | generator only |
| Target object | target-table | real export |
| Target Pre SQL / Post SQL | target-pre-sql, target-post-sql (`advancedProperties` named `Pre SQL` / `Post SQL`) | properties exist, empty, in a real export |
| Transformation links | field-links (`content.links`) | real export |

## Parameter and expression syntax
- `$$PARAM` tokens appear inside SQL strings and expressions. A lineage parser must substitute defaults or mark the reference dynamic.
- Expression fields use the Informatica expression language (SUM, IIF), not SQL.
- Parameter file or task overrides can change table names at run time, so static lineage is a best-effort guess.

## Lineage pitfalls
- Links are between transformations (`fromTransformation` / `toTransformation` are `##ID` references to `$$ID`), not ports. Field flow uses name or all-fields rules.
- Pre-SQL and post-SQL run outside the data path; they can delete or update tables without any link.
- Third-party probes report that some relational writers ignore the transformation-level Pre SQL and read writer attributes `preSQL` / `postSQL` (in the adapter's runtime attributes) instead; check both.
- A source custom query bypasses the port list, so the output columns come from the SQL.
- Lookup SQL reads a second source that does not appear in the main link chain.

## Doc links
- Export REST reference: https://onlinehelp.informatica.com/IICS/prod/CDI/en/tt-cloud-rest-api/Exporting_objects.html
- Asset export guide: https://onlinehelp.informatica.com/IICS/prod/dq/en/eq-cloud-asset-management/Asset_export.html
- Asset migration: https://onlinehelp.informatica.com/IICS/prod/CDI/en/vv-ingest-cloud-tasks/Asset_migration.html
