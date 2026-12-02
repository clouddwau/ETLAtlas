# Authoring guide

**One idea per case** at `smoke` and `standard` tier; realistic multi-feature scripts belong in `hard`.

**Writing SQL.** Write your own SQL with neutral names (sales, orders, customers). Keep inputs short: 5–40 lines.
Use the dialect's real habits: T-SQL without semicolons and with `GO`, Snowflake `$$` bodies, Oracle `/`.

**Writing expected lineage.**
- List every dataset a statement reads or writes, including temp tables (`kind: temp_table`) and files.
- Leave out CTEs and subqueries; connect columns end to end through them.
- Mark filter/join/group-by influence as `indirect/*` (optional by default).
- If lineage depends on runtime values (dynamic SQL), resolve it with the values in the script or in
  `bindings.yaml` and say so in `notes`.

**Drafting from a parser.** `etlatlas draft --case <id>` writes a `split.yaml` from sqlparse output. Treat it as a
starting point: fix every span and type, and keep `provenance.reviewed: false` until a person has checked it.

**Provenance.** `origin` is `authored` (written for ETLAtlas), `adapted-from-docs` (inspired by a vendor example,
rewritten, linked in `reference`), `anonymized` (real code you own, scrubbed) or `generated`. Never copy vendor text.

**Registry and formats.** Many entries were researched from public documentation and some details are marked
unverified in `notes`. Corrections should cite vendor documentation.
