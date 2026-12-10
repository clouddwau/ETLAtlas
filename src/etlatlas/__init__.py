"""ETLAtlas: corpus and schemas of proprietary SQL dialects and ETL formats for lineage parsers."""
from .core import Case, cases, corpus_hash, dialects, features, root, statement_types, tools

__version__ = "0.2.0"
__all__ = ["Case", "cases", "corpus_hash", "dialects", "features", "root", "statement_types", "tools", "__version__"]
