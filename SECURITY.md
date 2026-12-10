# Security

ETLAtlas is a test corpus and a set of command-line tools. It runs third-party parsers on the corpus during
`etlatlas bench`, and reads files you point it at during `etlatlas survey` and `etlatlas extract`.

## Reporting a vulnerability

Report it privately through GitHub: on the
[Security tab](https://github.com/clouddwau/ETLAtlas/security), choose **Report a vulnerability**. Don't open a
public issue.

Examples:
- A secret, credential or personal data that slipped into a case. CI scans for secrets, but report anything it missed.
- A crafted ETL artifact or SQL file that makes `extract` or `survey` read or write outside the paths it was given,
  or run code.
- A problem in the release workflow that could let someone publish a package they did not build.

A bug in a parser that ETLAtlas benchmarks belongs to that parser's project.

## Supported versions

Fixes go into the latest release.
