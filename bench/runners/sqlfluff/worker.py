"""sqlfluff worker: units as JSON on stdin ([{key, sql, dialect}]), {key: reply} on stdout.

Parses each unit with sqlfluff's Linter. Replies with the top-level statements (source span and sqlfluff's own
segment types) and every leaf token (source span and its types), so the adapter can score splits, statement types
and token classes without importing sqlfluff.
"""
import json
import logging
import sys


def main():
    logging.disable(logging.CRITICAL)
    from sqlfluff.core import Linter
    out = {}
    for u in json.loads(sys.stdin.buffer.read().decode("utf-8")):
        try:
            sql = u["sql"]
            parsed = Linter(dialect=u["dialect"]).parse_string(sql)
            tree = parsed.tree
            if tree is None:
                out[u["key"]] = {"fatal": "no parse tree: " + "; ".join(str(v)[:100] for v in parsed.violations[:2])}
                continue
            stmts = []
            for s in tree.recursive_crawl("statement", recurse_into=False):
                sl = s.pos_marker.source_slice
                kids = [c.get_type() for c in s.segments if c.is_code]
                stmts.append({"start": sl.start, "end": sl.stop, "type": kids[0] if kids else "unknown",
                              "kids": [c.get_type() for c in s.segments[0].segments if c.is_code] if kids else [],
                              "text": sql[sl.start:sl.stop]})
            toks = []
            for r in tree.raw_segments:
                sl = r.pos_marker.source_slice
                if r.is_meta or sl.stop <= sl.start:
                    continue
                toks.append([sl.start, sl.stop, sorted(r.class_types)])
            out[u["key"]] = {"statements": stmts, "tokens": toks,
                             "unparsable": [x.raw[:60] for x in tree.recursive_crawl("unparsable")],
                             "violations": [str(v)[:150] for v in parsed.violations][:3]}
        except BaseException as e:
            out[u["key"]] = {"fatal": f"{type(e).__name__}: {str(e)[:200]}"}
    sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))


if __name__ == "__main__":
    main()
