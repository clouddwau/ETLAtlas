# Versioning

ETLAtlas versions the corpus and the tooling together, as one package. Scores are comparable only between runs
on the same corpus. Cite the version, or the `corpus_sha256` that `etlatlas --version` and the bench result
files report, next to any number you publish.

| Change | Version bump | Examples |
|---|---|---|
| Breaking change to the case format (`schemas/v1`) or to the bundle layout | major | A field renamed or removed, a new required field |
| New cases, dialects, ETL tools, features, runners or commands | minor | 20 PostgreSQL cases, a dbt format, a sqlfluff runner |
| Corrections to existing expectations, registry entries or tooling | patch | A wrong column edge fixed, a statement type corrected |

Until 1.0, minor versions may also correct expectations, and the case format may gain optional fields. The
format stays `schemas/v1`, and existing v1 files stay valid.

**Case ids never change.** A case that moves keeps its old id in `aliases`, so results keyed by case id stay
comparable across versions.

**What changed.** Each release's notes and [CHANGELOG.md](../CHANGELOG.md) list added cases and every corrected
expectation, so you can tell whether a score changed because of your parser or because of the corpus.
