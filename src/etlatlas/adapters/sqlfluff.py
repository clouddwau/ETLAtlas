"""sqlfluff runner (L1 statement split and types, L2 token classes), run in a subprocess.

sqlfluff is a linter and does no lineage, so the runner is scored on splitting and lexing only. Its dialects are
named in `parser_dialects.sqlfluff`; ETLAtlas dialects without one are skipped. Statement types are sqlfluff's
segment types mapped here to ETLAtlas type ids (CANONICAL_TYPES); a statement type sqlfluff has no segment for
is reported as `unknown`. Tokens are the parse tree's leaves, so a keyword or identifier is what the dialect's
grammar made of it, not what the lexer alone saw.
"""
from __future__ import annotations

import re

from . import _worker, result

NAME = "sqlfluff"
DIALECT_AWARE = True
CANONICAL_TYPES = True

TYPES = {
    "select_statement": "select", "with_compound_statement": "select", "set_expression": "select",
    "insert_statement": "insert", "update_statement": "update", "delete_statement": "delete",
    "merge_statement": "merge", "copy_into_table_statement": "copy_into", "copy_into_location_statement": "unload",
    "copy_statement": "copy_into", "create_view_statement": "create_view", "create_materialized_view_statement": "create_materialized_view",
    "create_procedure_statement": "create_procedure", "create_function_statement": "create_function",
    "create_schema_statement": "create_schema", "create_stage_statement": "create_stage",
    "create_file_format_segment": "create_file_format", "create_external_table_statement": "create_external_table",
    "alter_table_statement": "alter_table", "rename_statement": "rename_table", "drop_table_statement": "drop_table",
    "drop_view_statement": "drop_view", "truncate_table_statement": "truncate_table", "grant_statement": "grant",
    "access_statement": "grant", "revoke_statement": "revoke", "declare_segment": "declare", "set_segment": "set_variable",
    "set_statement": "set_variable", "if_then_statement": "if", "use_statement": "use", "execute_script_statement": "execute",
    "exec_statement": "execute", "call_statement": "execute", "transaction_statement": "transaction",
    "begin_end_block": "anonymous_block", "unload_statement": "unload", "refresh_materialized_view_statement": "refresh_materialized_view",
    "optimize_table_statement": "optimize", "repair_table_statement": "repair_table",
}
QUERY = {"select_statement", "with_compound_statement", "set_expression"}
CLASSES = {  # sqlfluff segment class_types -> ETLAtlas token classes
    "keyword": "keyword", "naked_identifier": "identifier", "quoted_identifier": "identifier",
    "numeric_literal": "number", "quoted_literal": "string", "comment": "comment", "inline_comment": "comment",
    "block_comment": "comment", "comparison_operator": "operator", "binary_operator": "operator",
    "function_name_identifier": "function", "tsql_variable": "variable", "parameter": "variable",
}


def version() -> str:
    return _worker.version(NAME, "sqlfluff")


def statement_type(raw: str, kids: list[str], text: str) -> str:
    if raw == "create_table_statement":
        return "create_table_as_select" if QUERY & set(kids) else "create_table"
    if raw == "create_view_statement" and re.match(r"\s*create\s+(or\s+\w+\s+)?materialized\b", text, re.I):
        return "create_materialized_view"
    return TYPES.get(raw, "unknown")


def normalise(sql: str, r: dict) -> dict:
    if "fatal" in r:
        return result(ok=False, error=r["fatal"])
    stmts = [{"text": s["text"], "type": statement_type(s["type"], s["kids"], s["text"])} for s in r["statements"]]
    spans: dict[tuple[int, int], set[str]] = {}
    for a, b, types in r["tokens"]:
        spans[(a, b)] = {CLASSES[t] for t in types if t in CLASSES}

    def tokens_at(offset: int, text: str) -> set[str]:
        return spans.get((offset, offset + len(text)), set())
    errors = [f"unparsable: {x}" for x in r["unparsable"][:2]] + r["violations"][:1]
    return result(ok=not errors, error="; ".join(errors)[:200] or None, statements=stmts, tokens=tokens_at)


def run_many(units: list[dict], **_) -> dict[str, dict]:
    payload = [{"key": u["key"], "sql": u["sql"], "dialect": u["dialect"]["parser_dialects"][NAME]} for u in units]
    out = _worker.call(NAME, "sqlfluff", payload)
    if isinstance(out, str):
        return {u["key"]: result(ok=False, error=f"runner failed: {out[-200:]}") for u in units}
    return {u["key"]: normalise(u["sql"], out[u["key"]]) for u in units}
