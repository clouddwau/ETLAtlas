"""Check a pull request against the tool-neutrality rule in CONTRIBUTING.md: a change to corpus expectations
must not come in the same PR as a change to an adapter, a runner or scoring code.

    python -m etlatlas.neutrality origin/main     # compares HEAD with its merge base on origin/main
"""
from __future__ import annotations

import re
import subprocess
import sys

EXPECTATIONS = re.compile(r"^corpus/.+/(split|expected|lexical|embedded)\.yaml$")
SCORING = re.compile(r"^(src/etlatlas/adapters/|src/etlatlas/score\.py$|src/etlatlas/bench\.py$|bench/runners/)")


def check(paths: list[str]) -> tuple[list[str], list[str]]:
    """Returns (expectation files, scoring files) changed; both non-empty means the PR breaks the rule."""
    exp = sorted(p for p in paths if EXPECTATIONS.match(p))
    scoring = sorted(p for p in paths if SCORING.match(p) and "/node_modules/" not in p)
    return exp, scoring


def changed(base: str) -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"], capture_output=True, text=True, check=True)
    return [p for p in out.stdout.splitlines() if p]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    exp, scoring = check(changed(argv[0] if argv else "origin/main"))
    if exp and scoring:
        print("This PR changes corpus expectations and scoring code together. Split it into two PRs so each can be\n"
              "reviewed on its own (see Tool neutrality in CONTRIBUTING.md).\n")
        print("Expectations:\n  " + "\n  ".join(exp) + "\nScoring code:\n  " + "\n  ".join(scoring))
        return 1
    print(f"ok: {len(exp)} expectation file(s), {len(scoring)} scoring file(s) changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
