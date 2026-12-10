# Reviewing cases by hand

Every case must be engine-verified, reviewed by a maintainer, or AI-reviewed before 1.0 (see
[AI review](#ai-review) for what that level means and how it is labelled). Cases that cannot run on an engine
we have (Snowflake, Redshift, BigQuery, Teradata, ETL extraction and lineage, and so on) are reviewed by
reading their expected answers with `etlatlas review`. The trust rule is `etlatlas.core.trust_status`; the site's
[review queue](https://clouddwau.github.io/ETLAtlas/review.html) uses the same rule.

## Running it

```powershell
uv run etlatlas review --list                  # the queue: id, dialect or tool, trust status
uv run etlatlas review                         # review every unreviewed case, one at a time
uv run etlatlas review --dialect snowflake     # one dialect (or --tool ssis)
uv run etlatlas review --case sql/snowflake/merge-with-delete   # specific cases or id prefixes
uv run etlatlas review --all                   # include engine-verified and reviewed cases
```

`--reviewer NAME` sets the name recorded on approval; the default is `git config user.name`. Type the key and
press Enter:

| Key | Does |
|---|---|
| `a` | Approve: sets `provenance.reviewed: true`, `reviewed_by` and `reviewed_on` (today) in `case.yaml`. Nothing else in the file changes. |
| `f` | Flag: asks for a note, appends it to `out/review-flags.md` (not committed) and prints a `gh issue create` command for the "wrong expectation" template. Nothing in the case changes. |
| `s` | Skip. |
| `o` | Open the case folder. |
| `q` | Quit. Approvals already made stay. |

Approve only what you have read. The tool never approves anything on its own; commit the edited `case.yaml`
files yourself.

## What to check

The view shows the case's own files. Read each block against the real engine's documented behaviour, not
against what any parser outputs (see Tool neutrality in [CONTRIBUTING.md](../CONTRIBUTING.md)).

1. **Split boundaries.** Each statement's line span starts at its first token and ends at the last one of the
   same statement. Check that semicolons inside strings, comments, procedure bodies and `BEGIN ... END` blocks
   do not split a statement, that batch separators (`GO`, `/`) are not statements, and that every statement has
   the right type.
2. **Token checks.** The position (`line:col`, 1-based), the text and the class of each token are what the
   engine's lexer produces: `-` in `a-1` is an operator then a number, `1E+3` is one number.
3. **Read and write tables.** For each statement or process, the tables read and the tables written. A table
   read only in a subquery, a join or a `USING` clause still counts; a CTE or derived table is not a dataset;
   targets of `INSERT`, `MERGE`, `CREATE TABLE AS`, `COPY INTO` are writes. Names match the catalog and
   namespace shown.
4. **Column edges.** Each `target <- sources` line lists every source column the target value depends on, no
   more and no fewer. Constants have no source. `SELECT *` needs the catalog to expand.
5. **Edge kinds.** `direct/identity` is a plain copy, `direct/transformation` is computed from the sources,
   `direct/aggregation` is an aggregate, and `indirect/...` kinds (filter, join, group-by, sort, window,
   conditional) are columns that only decide which rows or how they are grouped. Check each one is in the
   right group.
6. **ETL cases.** The fragment shown is the SQL at the stated file and locator after parameters are resolved;
   its split and the process it belongs to are right; the lineage is what the tool runs, including activities
   that are not SQL (copy mappings, lookups).

## Approve, flag or skip

- **Approve** when every block above is correct and you could defend it from the engine's documentation.
- **Flag** when something is wrong or you can see it is wrong but cannot fix it now: a wrong span or type, a
  missing or extra table, a column edge with the wrong sources or kind. Write one line naming the file
  (`split.yaml`, `expected.yaml`, `lexical.yaml`, `embedded.yaml`) and the entry. Paste the printed
  `gh issue create` command to open the issue, and add the documentation link or engine run as evidence.
  A corrected expectation goes in its own pull request and is listed in the CHANGELOG.
- **Skip** when you are not sure and want to look something up. Skipped cases stay in the queue.

## AI review

Cases that no local engine can run may instead get an independent AI review. A model that did not write the case
reads it with the same checklist as above, checks each expectation against the vendor's documentation, fixes
anything wrong in a separate PR that cites the docs, and then records the review:

```powershell
uv run etlatlas review --ai-approve --case sql/snowflake/merge-with-delete --reviewer "Claude Sonnet 5.5" `
  --source https://docs.snowflake.com/en/sql-reference/sql/merge --note "split, tables and column edges match the docs"
```

This writes `provenance.ai_reviewed` (`reviewer`, `date`, `sources`, `notes`) and never touches `reviewed`. It is
its own trust level, ranked below an engine run and a maintainer's review, and the site labels it as AI-reviewed so
users can tell it apart. A maintainer who later approves the case with `a` outranks it. AI-reviewed cases are not
in the default queue; `--all` shows them.

