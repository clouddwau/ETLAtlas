# Contributing

1. Read [docs/case-format.md](docs/case-format.md) and [docs/authoring-guide.md](docs/authoring-guide.md).
2. Add a case under `corpus/sql/<dialect>/<slug>/` or `corpus/etl/<tool>/<slug>/`. The `id` in `case.yaml` must equal that path.
3. Run `uv run etlatlas validate`, `uv run pytest` and `uv run etlatlas coverage` (CI fails if `docs/coverage.md` is stale).

Rules:
- No customer or employer code, even anonymised, unless you own it and say so in `provenance`.
- Do not copy vendor documentation examples, XSD/DTD/JSON schemas or sample projects. Link them in `provenance.reference` and write your own equivalent.
- No secrets. Connection strings and passwords are placeholders such as `<secret>`; CI runs a secret scan.
- Expected results drafted from a parser (`etlatlas draft`) must be checked by a person and `provenance.reviewed` set to `true`.
- Corrections to registry or format entries should cite vendor documentation.
